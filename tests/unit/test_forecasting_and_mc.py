"""
Unit tests for Workstream 4: Weekly-Seasonal Holt-Winters + 90% Split-Conformal PortWatch
Forecasting, Empirical Drop-Recovery Curve Fitting, and Monte Carlo CVaR Scenario Sampling.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from asci.api.main import create_app
from asci.core.contracts import PipelineConfig
from asci.core.registry import get_canonical_registry
from asci.core.state import DisruptionEvent, DisruptionEventType, PipelineState, PipelineStatus
from asci.stages import WalkingSkeletonPipeline
from asci.uskl.forecasting import fit_empirical_recovery_curve, forecast_port_calls
from asci.uskl.timeseries_store import PortObservation, TimeSeriesStore


def _make_seasonal_series(
    entity_id: str = "PORT_CHENNAI",
    days: int = 35,
    base: float = 12.0,
    with_drop_at: int | None = None,
) -> list[PortObservation]:
    start = datetime(2026, 11, 1, tzinfo=UTC)
    obs: list[PortObservation] = []
    for i in range(days):
        dt = (start + timedelta(days=i)).strftime("%Y-%m-%d")
        seasonal = 2.5 * math.sin(2.0 * math.pi * (i % 7) / 7.0)
        calls = max(0.5, round(base + seasonal + (0.2 if i % 2 == 0 else -0.2), 2))
        if with_drop_at is not None and with_drop_at <= i < with_drop_at + 4:
            offset = i - with_drop_at
            factor = [0.25, 0.45, 0.70, 0.90][offset]
            calls = round(base * factor, 2)
        obs.append(PortObservation(entity_id=entity_id, obs_date=dt, vessel_calls=calls, teu_volume=None))
    return obs


def test_holt_winters_conformal_and_sparse_fallback():
    obs_35 = _make_seasonal_series(days=35)
    res = forecast_port_calls("PORT_CHENNAI", obs_35, horizon_days=7)
    assert res.method == "seasonal_holt_winters_conformal"
    assert res.coverage_guaranteed is True and res.calibration_size >= 9
    assert res.seasonal_period == 7
    assert res.observation_count == 35
    assert len(res.points) == 7
    assert res.conformal_q90 > 0.0
    for pt in res.points:
        assert 0.0 <= pt.lower_90 <= pt.predicted_calls <= pt.upper_90

    obs_short = _make_seasonal_series(days=8)
    res_short = forecast_port_calls("PORT_CHENNAI", obs_short, horizon_days=5)
    # 7 residuals < 9 needed for a 90% split-conformal quantile: honest residual interval, no guarantee.
    assert res_short.method == "ewma_residual_interval"
    assert res_short.coverage_guaranteed is False
    assert len(res_short.points) == 5

    res_sparse = forecast_port_calls("PORT_CHENNAI", obs_short[:3], horizon_days=7)
    assert res_sparse.method == "insufficient_data"
    assert res_sparse.points == []


def test_empirical_recovery_fitting_extracts_drop_episode():
    obs = _make_seasonal_series(days=30, base=15.0, with_drop_at=18)
    mean_curve, episodes = fit_empirical_recovery_curve(obs, drop_threshold_ratio=0.70, max_days=6)
    assert len(episodes) >= 1
    assert len(mean_curve) >= 4
    assert mean_curve[0] < 0.50
    assert mean_curve[-1] > mean_curve[0]
    assert all(0.05 <= v <= 1.0 for v in mean_curve)


def test_monte_carlo_cvar_pipeline_determinism_and_dual_verification():
    cfg = PipelineConfig(
        network_scale="v0_core",
        risk_mode="CVAR",
        controller_mode="rule_router",
        scenario_sampling_mode="monte_carlo",
        scenario_count=15,
        random_seed=42,
    )
    pipe = WalkingSkeletonPipeline.from_config(cfg)
    obs = _make_seasonal_series(entity_id="PORT_CHENNAI", days=28, base=14.0, with_drop_at=16)
    pipe.stage_c.timeseries_store.ingest_observations(obs)

    ev = DisruptionEvent(
        event_id="EVT_MC_001",
        event_type=DisruptionEventType.HAZARD_PORT,
        primary_entity_id="PORT_CHENNAI",
        affected_entity_ids=["PORT_CHENNAI", "PLANT_ORAGADAM"],
        severity=0.75,
        estimated_duration_days=3.0,
        source_feed="TEST",
        raw_headline="Storm disruption at Chennai Port",
        raw_text="Storm surge suspends Chennai Port container operations.",
        timestamp=datetime(2026, 12, 1, tzinfo=UTC),
        corroboration_count=1,
        confidence=0.90,
    )
    init = PipelineState(session_id="SESS_MC_TEST", status=PipelineStatus.PERCEIVED, event=ev)
    out1, _ = pipe.run(init, cfg, random.Random(42))
    out2, _ = pipe.run(init, cfg, random.Random(42))

    assert len(out1.scenario_set) == 15
    assert abs(sum(s.probability for s in out1.scenario_set) - 1.0) < 1e-4
    assert out1.candidate_plan is not None
    assert out1.verification_report is not None and out1.verification_report.passed is True
    assert out1.candidate_plan.plan_id == out2.candidate_plan.plan_id  # type: ignore[union-attr]
    assert out1.candidate_plan.objective_cost == out2.candidate_plan.objective_cost  # type: ignore[union-attr]

    scen_trace = [t for t in out1.trace if t.operator_type.value == "SCENARIOS"][-1]
    assert scen_trace.metrics["scenario_sampling_mode"] == "monte_carlo"
    assert scen_trace.metrics["recovery_source"] == "empirical_portwatch"


def test_forecast_and_mc_plan_api_endpoints():
    reg = get_canonical_registry(network_scale="v2_india")
    assert reg.validate_id("PORT_MUNDRA")
    client = TestClient(create_app(network_scale="v2_india"))

    # Empty store initially returns insufficient_data cleanly with 200
    fc = client.get("/ports/PORT_MUNDRA/forecast", params={"horizon_days": 7})
    assert fc.status_code == 200
    assert fc.json()["entity_id"] == "PORT_MUNDRA"

    missing = client.get("/ports/PORT_NOT_REAL/forecast")
    assert missing.status_code == 404

    # Plan endpoint runs 15-scenario Monte Carlo CVaR by default
    ing = client.post(
        "/events",
        json={
            "raw_headline": "Cyclone swell slows Mundra Port",
            "raw_text": "High swells delay berthing at Mundra Port for 3 days.",
            "source_feed": "TEST",
        },
    )
    assert ing.status_code == 201
    eid = ing.json()["event_id"]

    planned = client.post(f"/events/{eid}/plan", json={"risk_mode": "CVAR"})
    assert planned.status_code == 200
    body = planned.json()
    assert body["plan"]["risk_mode"] == "CVAR"
    assert body["verification"]["passed"] is True

    # Ensure TimeSeriesStore contract remains intact cleanly
    ts = TimeSeriesStore(registry=reg)
    assert ts.forecast_entity_calls("PORT_MUNDRA").entity_id == "PORT_MUNDRA"
