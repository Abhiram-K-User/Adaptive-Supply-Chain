"""Unit tests for Workstream 5: Temperature-Calibrated MaskedMLPPolicy & Tier-3 GNN."""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from asci.api.main import create_app
from asci.core.contracts import PipelineConfig
from asci.core.state import (
    DisruptionEvent,
    DisruptionEventType,
    GraphContext,
    PipelineState,
    PipelineStatus,
)
from asci.policy import MaskedMLPPolicy, train_masked_mlp_controller
from asci.stages.stage_b_gnn import (
    Tier3GNNPropagationSimulator,
    propagate_graph_context_tier3_gnn,
)


def _sample_chennai_event() -> DisruptionEvent:
    headline = "PORT_CHENNAI cyclone berth disruption"
    return DisruptionEvent(
        event_id="EVT_WS5_CHENNAI",
        event_type=DisruptionEventType.PORT_CONGESTION_STRIKE,
        primary_entity_id="PORT_CHENNAI",
        affected_entity_ids=["PORT_CHENNAI", "PORT_KAMARAJAR"],
        severity=0.82,
        confidence=0.90,
        estimated_duration_days=4.5,
        source_feed="WORKSTREAM5_TEST",
        raw_headline=headline,
        raw_text=headline,
        timestamp=datetime(2026, 5, 1, 8, 0, tzinfo=UTC),
    )


def test_masked_mlp_temperature_calibration_and_roundtrip(tmp_path: Path) -> None:
    ckpt = tmp_path / "ws5_policy.pt"
    policy, report = train_masked_mlp_controller(
        num_episodes=250,
        epochs=15,
        seed=42,
        checkpoint_path=ckpt,
    )

    assert ckpt.exists()
    assert report.temperature > 0.0
    assert report.mask_violation_rate == 0.0
    assert report.ece <= report.ece_before_calibration + 1e-6

    reloaded, metadata = MaskedMLPPolicy.load_checkpoint(ckpt)
    assert abs(float(reloaded.temperature.item()) - report.temperature) < 1e-4
    assert abs(float(metadata["temperature"]) - report.temperature) < 1e-4

    sample_features = [0.75, 0.80, 0.25, 0.10, 0.50, 0.72, 0.67, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.40, 0.20]
    sample_mask = [False, False, False, True, True, True, False]
    op_a, probs_a = policy.predict_action(sample_features, sample_mask)
    op_b, probs_b = reloaded.predict_action(sample_features, sample_mask)
    assert op_a == op_b
    assert probs_a == probs_b
    for idx, allowed in enumerate(sample_mask):
        if not allowed:
            assert probs_a[idx] == 0.0


def test_tier3_gnn_propagation_bounded_and_deterministic() -> None:
    event = _sample_chennai_event()
    cfg = PipelineConfig(propagation_tier=3, k_hop_neighborhood=2, random_seed=42)
    sim = Tier3GNNPropagationSimulator()

    base_ctx = GraphContext(
        impacted_nodes=["PORT_CHENNAI", "PORT_KAMARAJAR"],
        node_capacity_multipliers={"PORT_CHENNAI": 0.25, "PORT_KAMARAJAR": 0.60},
        edge_capacity_multipliers={},
        k_hops=2,
    )
    state = PipelineState(
        session_id="SESS_WS5_GNN",
        event=event,
        graph_context=base_ctx,
        status=PipelineStatus.ANALYZED,
    )

    out_a, res_a = sim.run(state, cfg, random.Random(42))
    out_b, res_b = sim.run(state, cfg, random.Random(42))

    assert res_a.success is True
    assert res_b.success is True
    assert out_a.graph_context is not None
    assert out_b.graph_context is not None
    assert out_a.graph_context.propagation_tier == 3
    assert out_a.graph_context.propagated_node_delays_hrs == out_b.graph_context.propagated_node_delays_hrs
    assert out_a.graph_context.node_capacity_multipliers == out_b.graph_context.node_capacity_multipliers

    for delay in out_a.graph_context.propagated_node_delays_hrs.values():
        assert math.isfinite(delay)
        assert delay >= 0.0
    for mult in out_a.graph_context.node_capacity_multipliers.values():
        assert math.isfinite(mult)
        assert 0.05 <= mult <= 1.0
    for mult in out_a.graph_context.edge_capacity_multipliers.values():
        assert math.isfinite(mult)
        assert 0.05 <= mult <= 1.0

    # Also validate standalone helper
    n_m, e_m, d_h, impacted, _, _ = propagate_graph_context_tier3_gnn(
        graph_store=sim.graph_store,
        registry=sim.registry,
        affected_nodes=event.affected_entity_ids,
        severity=event.severity,
        k_hops=2,
        base_node_multipliers=base_ctx.node_capacity_multipliers,
        base_edge_multipliers={},
        seed=42,
    )
    assert len(impacted) >= 2
    assert all(0.05 <= v <= 1.0 for v in n_m.values())
    assert all(0.05 <= v <= 1.0 for v in e_m.values())
    assert all(v >= 0.0 for v in d_h.values())


def test_api_health_and_tier3_plan_endpoint(tmp_path: Path) -> None:
    app = create_app(network_scale="v0_core", data_dir=tmp_path)
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["policy_calibrated"] == "temperature_scaled"
    assert h_json["propagation_tiers"] == "1,2,3"

    ingest = client.post(
        "/events",
        json={
            "signal_id": "SIG_WS5_API",
            "source_feed": "PORT_ALERT",
            "trust_tier": "TIER_A",
            "raw_headline": "Kamarajar container terminal congestion",
            "raw_text": "Berth backlog delayed vessel turnaround at Kamarajar Port.",
            "primary_entity_id": "PORT_KAMARAJAR",
            "event_type": "PORT_CONGESTION_STRIKE",
            "severity": 0.72,
            "estimated_duration_days": 4.0,
        },
    )
    assert ingest.status_code == 201
    event_id = ingest.json()["event_id"]

    plan_resp = client.post(
        f"/events/{event_id}/plan",
        json={
            "propagation_tier": 3,
            "scenario_sampling_mode": "monte_carlo",
            "scenario_count": 7,
            "controller_mode": "learned_mlp",
            "enable_llm": False,
        },
    )
    assert plan_resp.status_code == 200
    body = plan_resp.json()
    assert body["status"] == "COMPLETED"
    assert body["plan"] is not None
    assert body["verification"]["passed"] is True

    trace_resp = client.get(f"/traces/{body['session_id']}")
    assert trace_resp.status_code == 200
    traces = trace_resp.json()
    graph_steps = [t for t in traces if t["operator_type"] == "GRAPH_ANALYZE"]
    assert len(graph_steps) >= 1
    assert graph_steps[-1]["metrics"]["propagation_tier"] == 3
