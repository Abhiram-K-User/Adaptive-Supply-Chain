"""Regression tests for the RAG / LLM / metric bugs fixed in the December 2026 audit."""

from __future__ import annotations

import math

import httpx

from asci.core.state import EvidenceItem, TrustTier
from asci.llm.client import LLMConfig, MultiProviderLLMClient
from asci.llm.entailment import NLIEntailmentVerifier
from asci.policy.train_mlp_controller import _compute_binary_auroc
from asci.stages.stage_c_controller import _merge_top_k


def _doc(cid: str, score: float, date: str = "2026-01-01") -> EvidenceItem:
    return EvidenceItem(
        citation_id=cid,
        source="test",
        trust_tier=TrustTier.TIER_A,
        entity_ids=[],
        snippet=f"snippet {cid}",
        publication_date=date,
        relevance_score=score,
    )


def test_rewrite_merge_keeps_best_evidence_not_oldest():
    weak = [_doc("CIT_A", 0.10), _doc("CIT_B", 0.11), _doc("CIT_C", 0.12)]
    strong = [_doc("CIT_D", 0.90), _doc("CIT_B", 0.50)]
    merged = _merge_top_k(weak, strong, k=3)
    assert [d.citation_id for d in merged] == ["CIT_D", "CIT_B", "CIT_C"]
    assert merged[1].relevance_score == 0.50  # higher score wins on duplicate citation


def _client(handler) -> MultiProviderLLMClient:
    cfg = LLMConfig(provider="groq", api_key="k", model="m")
    return MultiProviderLLMClient(config=cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_null_message_content_is_not_treated_as_text():
    res = _client(lambda req: httpx.Response(200, json={"choices": [{"message": {"content": None}}]})).complete(
        "s", "u"
    )
    assert res.used_live_llm is False
    assert res.text == ""


def test_rate_limited_request_is_retried(monkeypatch):
    monkeypatch.setattr("asci.llm.client.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    res = _client(handler).complete("s", "u")
    assert calls["n"] == 2
    assert res.used_live_llm is True and res.text == "ok"


def test_gemini_key_sent_in_header_not_url():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hi"}]}}]})

    cfg = LLMConfig(provider="gemini", api_key="secret-key", model="g")
    client = MultiProviderLLMClient(config=cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.complete("s", "u").used_live_llm is True
    assert "secret-key" not in seen["url"]
    assert seen["key"] == "secret-key"


def test_lexical_entailment_normalises_number_formatting():
    verifier = NLIEntailmentVerifier(enable_neural=False)
    facts = "Verified plan delivered 1234.0 TEU with 45.0% Road mode share."
    report = verifier.verify_claims(["The plan delivered 1,234 TEU with 45% road share."], [], solver_facts_text=facts)
    assert report.rejected_claims == []


def test_auroc_undefined_for_single_class():
    import numpy as np

    assert math.isnan(_compute_binary_auroc(np.array([1, 1, 1]), np.array([0.2, 0.5, 0.9])))


def test_teu_only_outcome_keeps_measured_vessel_calls():
    from asci.uskl.timeseries_store import PortObservation, TimeSeriesStore

    store = TimeSeriesStore()
    try:
        store.ingest_observations([PortObservation("PORT_CHENNAI", "2026-12-01", 9, None, "IMF_PORTWATCH_LIVE_VESSEL_CALLS_ONLY")])
        store.record_realized_outcome("PORT_CHENNAI", "HAZARD_PORT", 1, 3000.0, obs_date="2026-12-01")
        store.record_realized_outcome("PORT_CHENNAI", "HAZARD_PORT", 2, 3100.0, obs_date="2026-12-02")
        rows = {o.obs_date: o for o in store.query_recent_series("PORT_CHENNAI", window_days=3650)}
        assert rows["2026-12-01"].vessel_calls == 9  # not overwritten with 0
        assert rows["2026-12-01"].teu_volume == 3000.0
        assert "2026-12-02" not in rows  # no invented zero-calls day
    finally:
        store._conn.close()
