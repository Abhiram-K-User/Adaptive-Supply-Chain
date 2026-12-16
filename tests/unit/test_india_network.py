"""National network (v2_india): data provenance, graph integrity and offline planning."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from asci.api.main import create_app
from asci.core.registry import EntityType, get_canonical_registry
from asci.ingestion.gdacs_adapter import GDACSAdapter
from asci.ingestion.gdelt_rss_adapter import GDELTRSSAdapter
from asci.uskl.graph_store import CorridorGraphStore

SEEDS = Path(__file__).resolve().parents[2] / "data" / "seeds"


@pytest.fixture(scope="module")
def registry():
    return get_canonical_registry(network_scale="v2_india")


def test_registry_spans_india_with_provenance(registry):
    ports = registry.get_by_type(EntityType.PORT)
    plants = registry.get_by_type(EntityType.PLANT)
    assert len(ports) >= 12 and len(plants) >= 10
    states = {e.region for e in registry.all_entities().values()}
    # North, west, south and east India are all represented.
    for state in ("Haryana", "Gujarat", "Maharashtra", "Tamil Nadu", "West Bengal"):
        assert state in states
    for p in ports:
        assert p.metadata["portwatch_id"].startswith(("port", "fso"))
        assert p.capacity_teu_per_day and p.capacity_teu_per_day > 0
        assert p.metadata["capacity_basis"]
        assert p.metadata["baseline_daily_vessel_calls"] is not None
    for pl in plants:
        assert pl.metadata["annual_vehicle_capacity"] > 0
        assert pl.metadata["citations"]
        assert "model parameter" in pl.metadata["demand_basis"]


def test_sources_file_lists_citations_and_parameters():
    sources = json.loads((SEEDS / "india_sources.json").read_text(encoding="utf-8"))
    for key in ("IRC64", "PORTWATCH", "MSIL_2026", "FREIGHT_COST"):
        assert sources["citations"][key]["url"].startswith("http")
    for p in sources["model_parameters"].values():
        assert p["basis"]


def test_graph_every_plant_has_redundant_feeders(registry):
    gs = CorridorGraphStore.load_from_json(registry=registry, network_scale="v2_india")
    for plant in registry.get_by_type(EntityType.PLANT):
        assert gs.graph.in_degree(plant.id) >= 2, plant.id
    for _u, _v, attrs in gs.get_all_edges():
        assert attrs["distance_km"] > 0 and attrs["capacity_teu_per_day"] > 0 and attrs["base_cost_per_teu"] > 0
        assert attrs["provenance"]


def test_national_app_plans_a_real_entity_offline(monkeypatch):
    # No network: an operator-pasted report about a real port must still plan and verify.
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("offline")))
    client = TestClient(create_app(network_scale="v2_india"))
    health = client.get("/health").json()
    assert health["network_scale"] == "v2_india"
    ev = client.post("/events", json={
        "raw_headline": "Container operations suspended at Nhava Sheva",
        "raw_text": "JNPA terminals halted berthing for two days.",
        "source_feed": "OPERATOR", "trust_tier": "TIER_A", "enable_llm": False,
    })
    assert ev.status_code == 201, ev.text
    assert ev.json()["primary_entity_id"] == "PORT_JNPA"
    plan = client.post(f"/events/{ev.json()['event_id']}/plan", json={"risk_mode": "CVAR"})
    assert plan.status_code == 200, plan.text
    assert plan.json()["verification"]["passed"]
    # The bundled South India playbooks are not loaded on the national network.
    assert client.get("/evidence/search", params={"q": "cyclone Kamarajar"}).json() == []
    # Offline live sync reports sources as unavailable instead of loading sample alerts.
    rep = client.post("/ingest/live").json()
    assert rep["events_persisted"] == 0
    assert {s["fetch_mode"] for s in rep["source_statuses"]} == {"unavailable"}
    activity = client.get("/ports/activity").json()
    assert all(p["series"] == [] for p in activity["ports"])


def test_routes_lists_alternatives_with_disruptions(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("offline")))
    client = TestClient(create_app(network_scale="v2_india"))
    clear = client.get("/routes", params={"source": "Mundra", "destination": "Maruti Manesar"}).json()
    assert clear["source"]["id"] == "PORT_MUNDRA" and clear["destination"]["id"] == "PLANT_MARUTI_MANESAR"
    assert clear["route_count"] >= 3
    assert {"RAIL", "ROAD"} <= {m for r in clear["routes"] for m in r["modes"]}
    assert all(r["status"] == "CLEAR" and r["disruptions"] == [] for r in clear["routes"])
    for r in clear["routes"]:
        # Plants are never transit stops; totals equal the sum of the legs.
        assert all(n["type"] != "PLANT" for n in r["nodes"][1:-1])
        assert abs(r["distance_km"] - sum(leg["distance_km"] for leg in r["legs"])) < 0.5

    ev = client.post("/events", json={"raw_headline": "Truckers strike halts container movement at Mundra port",
                                      "raw_text": "Mundra trailer movement halted.", "source_feed": "OPERATOR",
                                      "trust_tier": "TIER_B", "enable_llm": False}).json()
    assert ev["affected_entity_ids"] == ["PORT_MUNDRA"]  # no look-alike fuzzy match ("Madras Port")
    hit = client.get("/routes", params={"source": "PORT_MUNDRA", "destination": "PLANT_MARUTI_MANESAR"}).json()
    # A disruption at the source hits every route equally: it is reported once as an endpoint
    # disruption and does not drive ranking; routes compete on the stops they can avoid.
    assert [d["event_id"] for d in hit["endpoint_disruptions"]] == [ev["event_id"]]
    assert all(d["at"] != "PORT_MUNDRA" for r in hit["routes"] for d in r["disruptions"])
    assert hit["routes"][0]["recommended"] is True and hit["recommendation"]["index"] == 0
    exposures = [r["disruption_exposure"] for r in hit["routes"]]
    assert exposures == sorted(exposures)
    # A route that avoids Mundra stays clear.
    other = client.get("/routes", params={"source": "PORT_JNPA", "destination": "PLANT_MARUTI_MANESAR"}).json()
    assert other["routes"][0]["status"] == "CLEAR"
    # Any pair gets at least the direct road option from the OSRM matrix.
    far = client.get("/routes", params={"source": "PLANT_HYUNDAI_CHENNAI", "destination": "ICD_TUGHLAKABAD"}).json()
    assert far["route_count"] >= 1
    assert client.get("/routes", params={"source": "nowhere-xyz", "destination": "Mundra"}).status_code == 404


def test_gdacs_rss_converts_india_items_only():
    xml = """<?xml version="1.0"?><rss xmlns:gdacs="http://www.gdacs.org"
      xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><channel>
      <item><title>Red alert for tropical cyclone X</title><description>TC near Andhra coast</description>
        <link>http://www.gdacs.org/report.aspx?eventid=1</link>
        <gdacs:fromdate>Thu, 10 Dec 2026 00:00:00 GMT</gdacs:fromdate><gdacs:todate>Sat, 12 Dec 2026 00:00:00 GMT</gdacs:todate>
        <geo:Point><geo:lat>16.9</geo:lat><geo:long>82.3</geo:long></geo:Point>
        <gdacs:eventtype>TC</gdacs:eventtype><gdacs:alertlevel>Red</gdacs:alertlevel>
        <gdacs:eventid>1</gdacs:eventid><gdacs:episodeid>3</gdacs:episodeid><gdacs:iso3>IND</gdacs:iso3></item>
      <item><title>Green forest fire in Australia</title><description>fire</description>
        <geo:Point><geo:lat>-19.9</geo:lat><geo:long>138.4</geo:long></geo:Point>
        <gdacs:eventtype>WF</gdacs:eventtype><gdacs:alertlevel>Green</gdacs:alertlevel><gdacs:iso3>AUS</gdacs:iso3></item>
      </channel></rss>"""
    fc = GDACSAdapter.rss_to_feature_collection(xml)
    assert len(fc["features"]) == 1
    sig = GDACSAdapter.parse_feature_collection(fc)[0]
    assert sig.latitude == 16.9 and sig.hint_severity == 0.88 and sig.hint_duration_days == 2.0


def test_news_relevance_uses_registry_terms(registry):
    adapter = GDELTRSSAdapter(registry=registry, national=True)
    assert adapter.is_corridor_relevant("Truckers strike halts container movement at Mundra port")
    assert adapter.is_corridor_relevant("Flooding closes roads around Manesar industrial belt")
    assert not adapter.is_corridor_relevant("Mundra port posts record quarterly revenue")
