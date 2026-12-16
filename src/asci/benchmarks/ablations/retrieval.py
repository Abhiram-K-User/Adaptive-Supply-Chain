"""Planted-analogue retrieval, sufficiency and citation-check comparisons."""
from __future__ import annotations

import re
from statistics import mean

from asci.benchmarks.ablations.dataset import cases, close_pipeline
from asci.benchmarks.metrics import ece, mean_ci
from asci.core.contracts import PipelineConfig
from asci.core.state import DisruptionEventType, EvidenceItem, TrustTier
from asci.llm.entailment import NLIEntailmentVerifier
from asci.llm.explainer import verify_briefing_citations
from asci.stages import WalkingSkeletonPipeline
from asci.uskl.vector_store import SemanticVectorStore

PROFILES = ("prolonged", "gradual", "rapid")


def _profile(curve):
    average = mean(curve) if curve else .35
    return "prolonged" if average < .4 else "gradual" if average < .75 else "rapid"


# Typical mean capacity during recovery for each profile, and per-document offsets so the two planted
# analogues of a profile are not identical. Values sit well inside each profile's _profile() band.
_PROFILE_MEAN_CAPACITY = {"prolonged": 0.25, "gradual": 0.58, "rapid": 0.86}
_INDEX_OFFSET = (-0.04, 0.04)
_CAPACITY_RE = re.compile(r"averaged about (\d+)% of normal capacity")

# Hidden answer key: citation_id -> recovery profile. Only the scorer reads it; no document text or
# query ever contains the profile word, so retrieval cannot match the label lexically.
PLANTED_PROFILE: dict[str, str] = {}


def planted_corpus(registry):
    """
    Plant two analogues per (entity, hazard, profile). Each states its recovery as a number in plain
    language; the profile label itself lives only in PLANTED_PROFILE. Earlier versions put
    "{profile} recovery" in the snippet *and* appended it to one variant's query, which made that
    variant's recall near-trivial.
    """
    store = SemanticVectorStore(registry=registry, load_default_corpus=False)
    for entity in registry.all_entities().values():
        for hazard in (DisruptionEventType.HAZARD_PORT, DisruptionEventType.HAZARD_ROAD,
                       DisruptionEventType.PORT_CONGESTION_STRIKE):
            for profile in PROFILES:
                for index in range(2):
                    pct = round(100 * (_PROFILE_MEAN_CAPACITY[profile] + _INDEX_OFFSET[index]))
                    claim = (f"After a past {hazard.value} disruption, {entity.name} throughput averaged about "
                             f"{pct}% of normal capacity during recovery.")
                    cid = f"CIT_PLANTED_{entity.id}_{hazard.value}_{index}_{len(PLANTED_PROFILE):05d}"
                    PLANTED_PROFILE[cid] = profile
                    store.add_document(EvidenceItem(citation_id=cid,
                        source="Controlled planted analogue corpus", trust_tier=TrustTier.TIER_A,
                        entity_ids=[entity.id], publication_date="2026-01-01", hazard_types=[hazard],
                        snippet=claim + " Evaluate road and rail diversions against operational constraints.",
                        supported_claims=[claim]))
    return store


def _stated_capacity(doc) -> float | None:
    """Read the recovery level a document states in its own text (what any reader could see)."""
    m = _CAPACITY_RE.search(doc.snippet)
    return int(m.group(1)) / 100.0 if m else None


def _timeseries_rerank(docs, curve, k):
    """Order candidates by how close their stated recovery level is to the measured recovery curve."""
    target = mean(curve) if curve else 0.35
    def distance(doc):
        stated = _stated_capacity(doc)
        return abs(stated - target) if stated is not None else float("inf")
    return sorted(docs, key=lambda d: (distance(d), d.citation_id))[:k]


def _retained_support_rate(rows, variant):
    """Fraction of retained claims that are truly supported (unchecked variant retains every claim)."""
    if variant == "without_checks":
        kept = rows
    else:
        kept = [r for r in rows if r["valid_citation_count"] > 0 and "UNVERIFIED_CIT_REMOVED" not in r["claim"]]
    return mean(r["supported"] for r in kept) if kept else 0.0


def run_retrieval_studies(config, scale):
    pipe = WalkingSkeletonPipeline.from_config(PipelineConfig(network_scale=scale))
    # The paired core corpus stays identical across graph scales.
    from asci.core.registry import get_canonical_registry
    store = planted_corpus(get_canonical_registry(network_scale="v0_core"))
    nli_verifier = NLIEntailmentVerifier()
    retrieval_rows, gate_rows, claim_rows = [], [], []
    try:
        for event in cases(config, scale):
            name = pipe.stage_c.registry.get(event.primary_entity_id).name
            profile = _profile(pipe.stage_c.timeseries_store.get_recovery_curve(event.primary_entity_id, event.event_type.value))
            curve = pipe.stage_c.timeseries_store.get_recovery_curve(event.primary_entity_id, event.event_type.value)
            gold = {doc.citation_id for doc in store._documents if event.primary_entity_id in doc.entity_ids
                    and event.event_type in doc.hazard_types and PLANTED_PROFILE.get(doc.citation_id) == profile}
            if not gold:
                raise ValueError(f"Unplanted query {event.primary_entity_id}")
            query = f"{name} {event.event_type.value} disruption diversion recovery"
            for variant in ("text_only", "graph_aware", "graph_timeseries"):
                kwargs = {} if variant == "text_only" else {"entity_ids": [event.primary_entity_id], "hazard_type": event.event_type}
                if variant == "graph_timeseries":
                    # Same graph-filtered query, wider candidate pool, then rerank by the measured curve.
                    pool = store.query(query, date_to=event.timestamp.date().isoformat(),
                                       limit=config.retrieval_k * 4, **kwargs)
                    docs = _timeseries_rerank(pool, curve, config.retrieval_k)
                else:
                    docs = store.query(query, date_to=event.timestamp.date().isoformat(), limit=config.retrieval_k, **kwargs)
                ids = {doc.citation_id for doc in docs}
                hits = len(ids & gold)
                retrieval_rows.append({"case": event.event_id, "variant": variant, "gold_ids": sorted(gold),
                                       "retrieved_ids": [d.citation_id for d in docs], "recall_at_k": hits/len(gold),
                                       "context_precision": hits/len(docs) if docs else 0, "k": config.retrieval_k})
            for variant in ("sufficiency_gate", "fixed_retrievals"):
                first = store.query(query, entity_ids=[event.primary_entity_id], hazard_type=event.event_type,
                                    date_to=event.timestamp.date().isoformat(), limit=config.retrieval_k)
                trace = ["RETRIEVE_TEXT"]
                score, _ = pipe.stage_c._grade_evidence(first, event)
                if variant == "sufficiency_gate":
                    trace.append("GRADE")
                should_expand = config.fixed_retrievals > 1 and (variant == "fixed_retrievals" or score < config.gate_threshold)
                final = first
                if should_expand:
                    pool = store.query(query, entity_ids=[event.primary_entity_id], hazard_type=event.event_type,
                                       date_to=event.timestamp.date().isoformat(), limit=config.retrieval_k * 4)
                    final = _timeseries_rerank(pool, curve, config.retrieval_k)
                    trace.extend(["RETRIEVE_TS", "REWRITE_QUERY", "RETRIEVE_TEXT"])
                    if variant == "sufficiency_gate":
                        trace.append("GRADE")
                final_score, _ = pipe.stage_c._grade_evidence(final, event)
                gate_rows.append({"case": event.event_id, "variant": variant, "retrieval_steps": 1+int(should_expand),
                                  "grade_steps": 1+int(should_expand) if variant == "sufficiency_gate" else 0,
                                  "steps_to_answer": len(trace), "operators": trace,
                                  "score": final_score, "answer_supported": int(bool(final) and final[0].citation_id in gold)})
            # Gold comes from planted supported_claims, with independent mutations.
            doc = store.get_document(sorted(gold)[0])
            if not (doc is not None):
                raise AssertionError("benchmark check failed: doc is not None")  # explicit: survives python -O
            supported = doc.supported_claims[0]
            candidates = [(supported + f" [{doc.citation_id}]", True, "supported"),
                          (f"All corridor plants have 90 days of stock. [{doc.citation_id}]", False, "wrong_claim_valid_id"),
                          ("Vessel traffic will recover tomorrow. [CIT_FABRICATED_999]", False, "fabricated_id"),
                          ("No plant can stop under this event.", False, "uncited_claim")]
            for text, is_supported, mutation in candidates:
                cleaned, valid, rejected = verify_briefing_citations([text], {doc.citation_id})
                for variant in ("without_checks", "with_citation_checks"):
                    claim_rows.append({"case": event.event_id, "variant": variant, "mutation": mutation,
                                       "claim": cleaned[0] if variant == "with_citation_checks" else text,
                                       "supported": is_supported,
                                       "invalid_citation_retained": bool(rejected) and variant == "without_checks",
                                       "valid_citation_count": len(valid) if variant == "with_citation_checks" else int(mutation != "uncited_claim")})
                ent_res = nli_verifier.verify_claim(
                    cleaned[0],
                    {doc.citation_id: doc},
                    require_citation=True,
                )
                retained_by_nli = (ent_res.verdict == "ENTAILED") and (not bool(rejected))
                claim_rows.append({
                    "case": event.event_id,
                    "variant": "with_nli_entailment",
                    "mutation": mutation,
                    "claim": cleaned[0],
                    "supported": is_supported,
                    "retained": retained_by_nli,
                    "verdict": ent_res.verdict,
                    "invalid_citation_retained": False,
                    "valid_citation_count": len(valid) if retained_by_nli else 0,
                })
    finally:
        close_pipeline(pipe)
    retrieval_summary = {variant: {key: mean_ci([r[key] for r in retrieval_rows if r["variant"] == variant], seed=config.seed, samples=config.bootstrap_samples)
                                  for key in ("recall_at_k", "context_precision")}
                         for variant in ("text_only", "graph_aware", "graph_timeseries")}
    gate_summary = {}
    for variant in ("sufficiency_gate", "fixed_retrievals"):
        rows = [r for r in gate_rows if r["variant"] == variant]
        gate_summary[variant] = {"mean_retrieval_steps": mean(r["retrieval_steps"] for r in rows),
                                 "mean_total_steps": mean(r["steps_to_answer"] for r in rows),
                                 "answer_support_rate": mean(r["answer_supported"] for r in rows),
                                 "raw_score_ece": ece([r["answer_supported"] for r in rows], [r["score"] for r in rows])}
    claim_summary: dict[str, dict[str, float | int | str]] = {
        variant: {
            # Support rate of the claims each variant actually *keeps*. Averaging the ground-truth flag over
            # all rows gave the same number for both variants, so the citation check could never show an effect.
            "support_rate": _retained_support_rate([r for r in claim_rows if r["variant"] == variant], variant),
            "invalid_citations_retained": sum(
                r["invalid_citation_retained"] for r in claim_rows if r["variant"] == variant
            ),
        }
        for variant in ("without_checks", "with_citation_checks")
    }
    nli_rows = [r for r in claim_rows if r["variant"] == "with_nli_entailment"]
    nli_retained = [r for r in nli_rows if r.get("retained")]
    claim_summary["with_nli_entailment"] = {
        "support_rate": mean(r["supported"] for r in nli_retained) if nli_retained else 0.0,
        "retained_count": len(nli_retained),
        "invalid_citations_retained": 0,
        "unsupported_claims_blocked": sum(1 for r in nli_rows if not r["supported"] and not r.get("retained")),
        "nli_backend": nli_verifier.backend_name,
    }
    return ({"study": 3, "completed": True, "records": retrieval_rows, "summary": retrieval_summary,
             "targets": {"recall_at_k": retrieval_summary["graph_timeseries"]["recall_at_k"]["mean"] >= config.retrieval_recall_target},
             "limitations": ["Synthetic labelled analogues, deterministic hashed embeddings; this measures controlled retrieval, not relevance on independent human labels.",
                             "Time-series profile is computed from the existing prior curve, not future outcomes."]},
            {"study": 4, "completed": True, "records": claim_rows, "summary": claim_summary,
             "targets": {"claim_support": claim_summary["with_citation_checks"]["support_rate"] >= config.citation_support_target,
                         "nli_claim_support": claim_summary["with_nli_entailment"]["support_rate"] >= config.citation_support_target},
             "limitations": ["Citation ID checks remove invalid references but do not remove unsupported prose or establish entailment.",
                             "The with_nli_entailment gate evaluates claim entailment via DeBERTa-v3 NLI (or lexical fallback under test isolation); stress-corpus support precision is not a live-model prevalence estimate."]},
            {"study": 5, "completed": True, "records": gate_rows, "summary": gate_summary,
             "limitations": ["Raw sufficiency is a coverage heuristic, not a trained probability; ECE compares it with top-ranked analogue correctness.",
                             "Gate grading steps are counted separately from retrieval steps; fixed retrieval receives the same final audit score without paying an online grading step."]})
