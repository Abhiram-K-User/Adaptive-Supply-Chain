"""
Unit tests for Workstream 2: Claim-Level NLI Entailment Gate, One-Shot Briefing Retry,
and Study 4 `with_nli_entailment` Ablation Evaluation.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx

from asci.benchmarks.ablations.dataset import AblationConfig
from asci.benchmarks.ablations.retrieval import run_retrieval_studies
from asci.core.contracts import PipelineConfig
from asci.core.registry import CanonicalEntityRegistry
from asci.core.state import (
    DisruptionEvent,
    DisruptionEventType,
    EvidenceItem,
    FlowAllocation,
    GraphContext,
    MitigationPlan,
    PipelineState,
    PipelineStatus,
    TrustTier,
)
from asci.llm import (
    LLMConfig,
    MultiProviderLLMClient,
    NLIEntailmentVerifier,
    PlanBriefingGenerator,
    decompose_claims,
)


def _sample_evidence() -> list[EvidenceItem]:
    return [
        EvidenceItem(
            citation_id="CIT_PLAYBOOK_CYCLONE_001",
            source="Chennai Port Trust Disaster SOP",
            trust_tier=TrustTier.TIER_A,
            entity_ids=["PORT_CHENNAI", "PORT_KAMARAJAR", "ICD_TONDIARPET"],
            region="Tamil Nadu",
            hazard_types=[DisruptionEventType.HAZARD_PORT],
            snippet=(
                "Severe cyclonic weather suspends Kamarajar Port operations within 6 hours. "
                "Divert container cargo via Chennai Port CFS and ICD Tondiarpet intermodal rail."
            ),
            supported_claims=[
                "Kamarajar Port operations suspend within 6 hours during cyclonic weather.",
                "Chennai Port and ICD Tondiarpet serve as diversion corridors.",
            ],
            publication_date="2026-08-15",
            relevance_score=0.95,
        )
    ]


def test_decompose_claims_preserves_decimals_and_citations():
    texts = [
        "Plan routed 5,300.0 TEU at cost 2,121,485.5 with 99.5% service level [CIT_PLAYBOOK_CYCLONE_001]. Divert cargo via ICD Tondiarpet railhead.",
        "Monitor 1.5 days cover margin.",
    ]
    claims = decompose_claims(texts)
    assert len(claims) == 3
    assert "5,300.0 TEU" in claims[0] and "[CIT_PLAYBOOK_CYCLONE_001]." in claims[0]
    assert claims[1] == "Divert cargo via ICD Tondiarpet railhead."
    assert claims[2] == "Monitor 1.5 days cover margin."


def test_nli_verifier_blocks_wrong_claim_even_with_valid_citation():
    verifier = NLIEntailmentVerifier(enable_neural=False)
    docs = _sample_evidence()
    by_id = {d.citation_id: d for d in docs}

    supported = verifier.verify_claim(
        "Kamarajar Port operations suspend during cyclonic weather via ICD Tondiarpet [CIT_PLAYBOOK_CYCLONE_001].",
        by_id,
        require_citation=True,
    )
    wrong_with_valid_id = verifier.verify_claim(
        "All corridor plants have 90 days of stock [CIT_PLAYBOOK_CYCLONE_001].",
        by_id,
        require_citation=True,
    )
    uncited = verifier.verify_claim(
        "No plant can stop under this event.",
        by_id,
        require_citation=True,
    )

    assert supported.verdict == "ENTAILED"
    assert wrong_with_valid_id.verdict != "ENTAILED"
    assert wrong_with_valid_id.contradiction_score >= 0.5
    assert uncited.verdict == "UNCITED"


def test_briefing_generator_retries_once_when_claim_fails_nli(registry: CanonicalEntityRegistry):
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode("utf-8")))
        if len(calls) == 1:
            payload = {
                "headline": "Cyclone response plan verified for Kamarajar Port.",
                "executive_summary": (
                    "Plan routed 500.0 TEU with 100.0% Intermodal Rail share [CIT_PLAYBOOK_CYCLONE_001]. "
                    "All assembly plants maintain 90 days of stock reserve [CIT_PLAYBOOK_CYCLONE_001]."
                ),
                "key_actions": [
                    "Divert cargo via Chennai Port and ICD Tondiarpet railhead [CIT_PLAYBOOK_CYCLONE_001]."
                ],
                "line_stop_watchouts": ["All plants hold 90 days reserve."],
            }
        else:
            payload = {
                "headline": "Cyclone response plan verified for Kamarajar Port.",
                "executive_summary": (
                    "Plan routed 500.0 TEU using 100.0% Intermodal Rail and 0.0% Road share "
                    "with 0.0 TEU unmet demand [CIT_PLAYBOOK_CYCLONE_001]."
                ),
                "key_actions": [
                    "Route 500.0 TEU of POWERTRAIN_CKD via Chennai Port and ICD Tondiarpet intermodal rail [CIT_PLAYBOOK_CYCLONE_001]."
                ],
                "line_stop_watchouts": [],
            }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    client = MultiProviderLLMClient(
        config=LLMConfig(provider="groq", api_key="mock-key"),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    gen = PlanBriefingGenerator(
        llm_client=client,
        registry=registry,
        entailment_verifier=NLIEntailmentVerifier(enable_neural=False),
    )

    ev = DisruptionEvent(
        event_id="EVT_NLI_01",
        event_type=DisruptionEventType.HAZARD_PORT,
        primary_entity_id="PORT_KAMARAJAR",
        affected_entity_ids=["PORT_KAMARAJAR", "PLANT_ORAGADAM"],
        severity=0.8,
        estimated_duration_days=3.0,
        source_feed="TEST",
        raw_headline="Cyclone alert near Kamarajar Port",
        raw_text="Severe cyclonic weather near Kamarajar Port.",
        timestamp=datetime(2026, 11, 15, tzinfo=UTC),
        corroboration_count=1,
        confidence=0.9,
    )
    plan = MitigationPlan(
        plan_id="PLAN_EVT_NLI_01_TEST",
        event_id=ev.event_id,
        solver_engine="OR_TOOLS_GLOP",
        risk_mode="CVAR",
        allocations=[
            FlowAllocation(
                origin_id="PORT_CHENNAI",
                destination_id="PLANT_ORAGADAM",
                commodity="POWERTRAIN_CKD",
                mode="INTERMODAL_RAIL",
                path=["PORT_CHENNAI", "ICD_TONDIARPET", "PLANT_ORAGADAM"],
                flow_teu=500.0,
                unit_cost=40.0,
                total_cost=20000.0,
            )
        ],
        mode_split={"ROAD": 0.0, "INTERMODAL_RAIL": 1.0},
        objective_cost=20000.0,
        unmet_demand_teu=0.0,
        summary="Rail diversion plan for Kamarajar Port disruption.",
        timestamp=ev.timestamp,
    )
    state = PipelineState(
        session_id="SESS_NLI_TEST",
        status=PipelineStatus.VERIFIED,
        event=ev,
        graph_context=GraphContext(
            affected_nodes=["PORT_KAMARAJAR", "PLANT_ORAGADAM"],
            affected_edges=[],
            node_capacity_multipliers={"PORT_KAMARAJAR": 0.3},
            edge_capacity_multipliers={},
            alternate_routes_available=2,
            time_to_line_stop_days={"PLANT_ORAGADAM": 2.0},
        ),
        evidence_set=_sample_evidence(),
        candidate_plan=plan,
    )

    briefing = gen.generate(state, PipelineConfig(enable_llm=True, llm_provider="groq"))
    assert len(calls) == 2
    assert briefing["entailment_verified"] is True
    assert briefing["claim_support_rate"] == 1.0
    assert briefing["rejected_claims"] == []
    assert "90 days" not in briefing["executive_summary"]


def test_study4_nli_gate_achieves_support_target():
    _, grounding, _ = run_retrieval_studies(AblationConfig(cases=2, bootstrap_samples=10), "v0_core")
    assert grounding["targets"]["claim_support"] is False
    assert grounding["targets"]["nli_claim_support"] is True
    assert grounding["summary"]["with_nli_entailment"]["support_rate"] >= 0.95
    assert grounding["summary"]["with_nli_entailment"]["unsupported_claims_blocked"] > 0
