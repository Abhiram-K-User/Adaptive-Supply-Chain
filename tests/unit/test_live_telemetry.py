"""
Unit tests for Workstream 3: Live Market FX (ECB Frankfurter), Weather-Coupled Speeds,
Optional TomTom Traffic Flow, and FastAPI Telemetry Endpoints.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from asci.api.main import create_app
from asci.core.registry import get_canonical_registry
from asci.ingestion.live_telemetry import LiveCorridorTelemetry
from asci.uskl.graph_store import CorridorGraphStore


def test_fx_scaling_is_idempotent_on_v2_india():
    """Repeated apply_to_graph_store() calls must scale from _seed_* baselines without compounding."""
    reg = get_canonical_registry(network_scale="v2_india")
    gs = CorridorGraphStore.load_from_json(registry=reg, network_scale="v2_india")

    sample_u, sample_v, sample_k, sample_data = next(iter(gs.graph.edges(keys=True, data=True)))
    orig_cost = float(sample_data["base_cost_per_teu"])

    def fx_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"amount": 1.0, "base": "USD", "date": "2026-12-15", "rates": {"INR": 80.0}})

    tele = LiveCorridorTelemetry(
        network_scale="v2_india",
        http_client=httpx.Client(transport=httpx.MockTransport(fx_handler)),
    )
    summary1 = tele.refresh_fx(force=True)
    assert summary1["fx_source"] == "ecb_frankfurter_live"
    assert summary1["live_usd_inr"] == 80.0

    tele.apply_to_graph_store(gs)
    scaled_once = float(gs.graph[sample_u][sample_v][sample_k]["base_cost_per_teu"])
    expected_factor = round(tele.build_usd_inr / 80.0, 6)
    assert scaled_once == pytest.approx(round(orig_cost * expected_factor, 2), rel=1e-3)

    # Second call must produce the exact same cost (never square the factor)
    tele.apply_to_graph_store(gs)
    scaled_twice = float(gs.graph[sample_u][sample_v][sample_k]["base_cost_per_teu"])
    assert scaled_twice == scaled_once


def test_weather_adjusts_road_and_rail_and_resets_on_green():
    """Severe weather slows ROAD/RAIL edges and returns cleanly to seed values once GREEN."""
    reg = get_canonical_registry(network_scale="v2_india")
    gs = CorridorGraphStore.load_from_json(registry=reg, network_scale="v2_india")

    road_edge = next(
        (u, v, k, d)
        for u, v, k, d in gs.graph.edges(keys=True, data=True)
        if d.get("mode") == "ROAD"
    )
    rail_edge = next(
        (u, v, k, d)
        for u, v, k, d in gs.graph.edges(keys=True, data=True)
        if "RAIL" in str(d.get("mode"))
    )
    ru, rv, rk, rdata = road_edge
    lu, lv, lk, ldata = rail_edge
    seed_road_time = float(rdata["transit_time_hrs"])
    seed_road_cap = float(rdata["capacity_teu_per_day"])
    seed_rail_time = float(ldata["transit_time_hrs"])

    tele = LiveCorridorTelemetry(network_scale="v2_india")
    tele.apply_to_graph_store(
        gs,
        weather_telemetry=[
            {"entity_id": ru, "alert_color": "RED", "rain_mm": 135.0, "wind_kmh": 85.0},
            {"entity_id": lu, "alert_color": "RED", "rain_mm": 135.0, "wind_kmh": 85.0},
        ],
    )
    assert gs.graph[ru][rv][rk]["transit_time_hrs"] == pytest.approx(round(seed_road_time / 0.55, 2))
    assert gs.graph[ru][rv][rk]["capacity_teu_per_day"] == pytest.approx(round(seed_road_cap * 0.60, 1))
    assert gs.graph[lu][lv][lk]["transit_time_hrs"] == pytest.approx(round(seed_rail_time / 0.85, 2))
    assert tele.weather_adjusted_edges > 0

    # Recovery to GREEN weather restores exact baseline transit time & capacity
    tele.apply_to_graph_store(
        gs,
        weather_telemetry=[{"entity_id": ru, "alert_color": "GREEN", "rain_mm": 2.0, "wind_kmh": 8.0}],
    )
    assert gs.graph[ru][rv][rk]["transit_time_hrs"] == pytest.approx(seed_road_time)
    assert gs.graph[ru][rv][rk]["capacity_teu_per_day"] == pytest.approx(seed_road_cap)


def test_tomtom_traffic_slows_road_and_handles_http_error(monkeypatch):
    """TomTom Traffic Flow halves speed when currentSpeed is 50% of freeFlowSpeed; errors fall back cleanly."""
    monkeypatch.setenv("TOMTOM_API_KEY", "mock-tomtom-key")
    reg = get_canonical_registry(network_scale="v2_india")
    gs = CorridorGraphStore.load_from_json(registry=reg, network_scale="v2_india")
    ru, rv, rk, rdata = next(
        (u, v, k, d)
        for u, v, k, d in gs.graph.edges(keys=True, data=True)
        if d.get("mode") == "ROAD"
    )
    seed_road_time = float(rdata["transit_time_hrs"])

    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"flowSegmentData": {"currentSpeed": 30, "freeFlowSpeed": 60}})

    tele = LiveCorridorTelemetry(
        network_scale="v2_india",
        http_client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
    )
    summary = tele.apply_to_graph_store(gs)
    assert summary["traffic_provider"] == "tomtom_live"
    assert summary["traffic_adjusted_edges"] > 0
    assert gs.graph[ru][rv][rk]["transit_time_hrs"] == pytest.approx(round(seed_road_time / 0.5, 2))

    # Error path must return None cleanly
    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "rate limit"})

    tele_err = LiveCorridorTelemetry(
        network_scale="v2_india",
        http_client=httpx.Client(transport=httpx.MockTransport(err_handler)),
    )
    assert tele_err.fetch_tomtom_speed_ratio(19.0, 73.0) is None
    assert tele_err.last_error is not None


def test_api_telemetry_endpoints_on_v2_india():
    """Verify GET /health, GET /sources, POST /telemetry/refresh, and GET /routes work on v2_india."""
    client = TestClient(create_app(network_scale="v2_india"))
    h = client.get("/health")
    assert h.status_code == 200
    assert "fx_source" in h.json()
    assert "telemetry_mode" in h.json()

    s = client.get("/sources")
    assert s.status_code == 200
    assert "live_telemetry" in s.json()

    ref = client.post("/telemetry/refresh")
    assert ref.status_code == 200
    assert ref.json()["network_scale"] == "v2_india"

    r = client.get("/routes", params={"source": "PORT_MUNDRA", "destination": "PLANT_MARUTI_MANESAR"})
    assert r.status_code == 200
    assert r.json()["route_count"] >= 1
