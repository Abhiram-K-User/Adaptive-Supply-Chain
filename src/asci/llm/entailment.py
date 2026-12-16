"""
Claim-Level Natural Language Inference (NLI) Entailment Gate for RAG Briefings (Workstream 2).

Verifies atomic claims in generated briefings against cited evidence snippets and
verified OR-Tools solver facts using `cross-encoder/nli-deberta-v3-small` (GPU/CPU)
with a deterministic lexical+numeric contradiction fallback for offline/unit-test isolation.
"""

from __future__ import annotations

import logging
import math
import os
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from asci.core.state import EvidenceItem
from asci.uskl.neural_rag import _resolve_device, neural_rag_allowed

logger = logging.getLogger(__name__)

DEFAULT_NLI_MODEL = os.environ.get("ASCI_NLI_MODEL", "cross-encoder/nli-deberta-v3-small")
_NLI_CACHE: dict[tuple[str, str], Any] = {}

_CIT_ID_RE = re.compile(r"\[(CIT_[A-Z0-9_]+)\]|\b(CIT_[A-Z0-9_]+)\b")
_CIT_STRIP_RE = re.compile(r"\s*\[(?:CIT_[A-Z0-9_]+|UNVERIFIED_CIT_REMOVED)\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")
_WORD_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
_TRAILING_ZERO_RE = re.compile(r"\b(\d+)\.0+\b")
# Upper bound on premise sentences scored per claim (keeps NLI latency bounded on long evidence sets).
_MAX_PREMISE_SENTENCES = 64


def _normalize_numbers(text: str) -> str:
    """Canonicalise numerals so '1,234.0' and '1234' compare equal in the lexical gate."""
    return _TRAILING_ZERO_RE.sub(r"\1", _THOUSANDS_RE.sub("", text))

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "onto", "across",
        "over", "under", "near", "have", "has", "had", "will", "would", "can", "could",
        "are", "was", "were", "been", "being", "all", "any", "its", "their", "these",
        "those", "than", "then", "when", "where", "which", "while", "during", "after",
        "before", "about", "using", "based", "per", "day", "days",
    }
)


class ClaimEntailmentResult(BaseModel):
    """Entailment verdict for a single atomic claim."""

    model_config = ConfigDict(frozen=True)

    claim: str
    cited_ids: list[str] = Field(default_factory=list)
    verdict: Literal["ENTAILED", "NEUTRAL", "CONTRADICTED", "UNCITED"]
    entailment_score: float = Field(ge=0.0, le=1.0)
    contradiction_score: float = Field(ge=0.0, le=1.0)
    backend: str


class BriefingEntailmentReport(BaseModel):
    """Aggregate NLI verification report across all claims in a briefing."""

    model_config = ConfigDict(frozen=True)

    results: list[ClaimEntailmentResult] = Field(default_factory=list)
    entailed_claims: list[str] = Field(default_factory=list)
    rejected_claims: list[str] = Field(default_factory=list)
    claim_support_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    backend: str


def decompose_claims(texts: list[str]) -> list[str]:
    """Split prose blocks into atomic sentences without splitting on decimals or abbreviations."""
    claims: list[str] = []
    for raw in texts:
        cleaned = str(raw or "").strip()
        if not cleaned:
            continue
        for part in _SENTENCE_SPLIT_RE.split(cleaned):
            sentence = part.strip()
            if sentence:
                claims.append(sentence)
    return claims


def _softmax3(logits: Any) -> tuple[float, float, float]:
    vals = [float(logits[0]), float(logits[1]), float(logits[2])]
    m = max(vals)
    exps = [math.exp(v - m) for v in vals]
    denom = sum(exps) or 1.0
    return exps[0] / denom, exps[1] / denom, exps[2] / denom


class NLIEntailmentVerifier:
    """
    Claim-level NLI verifier supporting DeBERTa-v3 CrossEncoder inference and
    a deterministic lexical+numeric contradiction fallback.
    """

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        enable_neural: bool | None = None,
        entailment_threshold: float = 0.45,
    ) -> None:
        # Read env at construction (not import) so values loaded later from `.env` take effect.
        self.model_name = model_name or os.environ.get("ASCI_NLI_MODEL") or DEFAULT_NLI_MODEL
        self.device = _resolve_device(device)
        self.entailment_threshold = entailment_threshold
        self._model: Any | None = None
        self._label_idx: tuple[int, int, int] = (0, 1, 2)  # contradiction, entailment, neutral

        want_neural = (
            enable_neural
            if enable_neural is not None
            else (
                os.environ.get("ASCI_NLI_ENABLED", "1").strip().lower() not in ("0", "false", "no")
                and neural_rag_allowed()
            )
        )
        if want_neural:
            try:
                key = (self.model_name, self.device)
                if key not in _NLI_CACHE:
                    from sentence_transformers import CrossEncoder

                    _NLI_CACHE[key] = CrossEncoder(self.model_name, device=self.device)
                self._model = _NLI_CACHE[key]
                self._label_idx = self._detect_label_indices(self._model)
            except Exception as exc:
                logger.warning("Falling back to lexical entailment verifier (%s): %s", self.model_name, exc)
                self._model = None

    @staticmethod
    def _detect_label_indices(model: Any) -> tuple[int, int, int]:
        id2label = getattr(getattr(getattr(model, "model", None), "config", None), "id2label", None) or {}
        con_idx, ent_idx, neu_idx = 0, 1, 2
        for idx, raw_lbl in id2label.items():
            lbl = str(raw_lbl).lower()
            i = int(idx)
            if "contradict" in lbl:
                con_idx = i
            elif "entail" in lbl:
                ent_idx = i
            elif "neutral" in lbl:
                neu_idx = i
        return con_idx, ent_idx, neu_idx

    @property
    def backend_name(self) -> str:
        return f"nli:{self.model_name}" if self._model is not None else "lexical-entailment-fallback"

    def _score_nli_pair(self, premise: str, hypothesis: str) -> tuple[float, float, float]:
        assert self._model is not None
        candidates = [premise]
        for sent in decompose_claims([premise]):
            if sent != premise:
                candidates.append(sent)
        # The full premise is truncated by the model's 512-token window, so every atomic sentence
        # must be scored individually; a 12-sentence cap silently dropped later premise facts.
        pairs = [(cand, hypothesis) for cand in candidates[: _MAX_PREMISE_SENTENCES + 1]]
        raw_rows = self._model.predict(pairs, show_progress_bar=False, batch_size=32)
        c_i, e_i, n_i = self._label_idx
        best_probs = (0.0, 0.0, 1.0)
        max_con = 0.0
        for row in raw_rows:
            p0, p1, p2 = _softmax3(row)
            probs = (p0, p1, p2)
            max_con = max(max_con, probs[c_i])
            if probs[e_i] >= best_probs[1]:
                best_probs = (probs[c_i], probs[e_i], probs[n_i])
        con_out = max_con if best_probs[1] < self.entailment_threshold else best_probs[0]
        return round(con_out, 4), round(best_probs[1], 4), round(best_probs[2], 4)

    @staticmethod
    def _score_lexical_fallback(premise: str, hypothesis: str) -> tuple[float, float, float]:
        prem_low = _normalize_numbers(premise.lower())
        hyp_low = _normalize_numbers(hypothesis.lower())

        prem_tokens = set(_WORD_RE.findall(prem_low))
        hyp_tokens = set(_WORD_RE.findall(hyp_low))

        prem_nums = {t for t in prem_tokens if any(ch.isdigit() for ch in t)}
        hyp_nums = {t for t in hyp_tokens if any(ch.isdigit() for ch in t)}
        if hyp_nums - prem_nums:
            return 0.85, 0.08, 0.07

        prem_words = {t for t in prem_tokens if len(t) >= 3 and t not in _STOPWORDS and not t.isdigit()}
        hyp_words = {t for t in hyp_tokens if len(t) >= 3 and t not in _STOPWORDS and not t.isdigit()}
        if not hyp_words:
            return 0.10, 0.50, 0.40

        overlap = len(hyp_words & prem_words) / max(1, len(hyp_words))
        if overlap >= 0.45:
            p_ent = round(min(0.95, 0.45 + 0.55 * overlap), 4)
            p_neu = round(max(0.0, 0.95 - p_ent), 4)
            return 0.05, p_ent, p_neu

        p_ent = round(overlap, 4)
        p_neu = round(max(0.0, 0.80 - overlap), 4)
        return 0.20, p_ent, p_neu

    def verify_claim(
        self,
        claim: str,
        evidence_by_id: dict[str, EvidenceItem],
        solver_facts_text: str = "",
        *,
        require_citation: bool = False,
    ) -> ClaimEntailmentResult:
        """Verify whether a single claim is entailed by its cited evidence and/or solver facts."""
        raw_cits = [m.group(1) or m.group(2) for m in _CIT_ID_RE.finditer(claim)]
        cited_ids = [cid for cid in dict.fromkeys(raw_cits) if cid in evidence_by_id]
        clean_hypothesis = _CIT_STRIP_RE.sub("", claim).strip()

        if require_citation and not cited_ids:
            return ClaimEntailmentResult(
                claim=claim,
                cited_ids=[],
                verdict="UNCITED",
                entailment_score=0.0,
                contradiction_score=0.0,
                backend=self.backend_name,
            )

        premise_parts: list[str] = []
        # Solver facts first: they are the authoritative source for plan numbers and must not be
        # the part that falls off the end of a truncated premise.
        if solver_facts_text.strip():
            premise_parts.append(solver_facts_text.strip())
        target_docs = (
            [evidence_by_id[cid] for cid in cited_ids]
            if cited_ids
            else ([] if require_citation else list(evidence_by_id.values()))
        )
        for doc in target_docs:
            premise_parts.append(doc.snippet)
            if doc.supported_claims:
                premise_parts.extend(doc.supported_claims)

        premise = " ".join(premise_parts).strip()
        if not premise or not clean_hypothesis:
            return ClaimEntailmentResult(
                claim=claim,
                cited_ids=cited_ids,
                verdict="NEUTRAL",
                entailment_score=0.0,
                contradiction_score=0.0,
                backend=self.backend_name,
            )

        if self._model is not None:
            p_con, p_ent, _ = self._score_nli_pair(premise, clean_hypothesis)
        else:
            p_con, p_ent, _ = self._score_lexical_fallback(premise, clean_hypothesis)

        if p_ent >= self.entailment_threshold and p_ent > p_con:
            verdict: Literal["ENTAILED", "NEUTRAL", "CONTRADICTED", "UNCITED"] = "ENTAILED"
        elif p_con >= 0.50:
            verdict = "CONTRADICTED"
        else:
            verdict = "NEUTRAL"

        return ClaimEntailmentResult(
            claim=claim,
            cited_ids=cited_ids,
            verdict=verdict,
            entailment_score=p_ent,
            contradiction_score=p_con,
            backend=self.backend_name,
        )

    def verify_claims(
        self,
        claims: list[str],
        evidence_items: list[EvidenceItem],
        solver_facts_text: str = "",
        *,
        require_citation: bool = False,
    ) -> BriefingEntailmentReport:
        """Evaluate every claim and summarize entailed vs rejected sentences."""
        evidence_by_id = {doc.citation_id: doc for doc in evidence_items}
        results = [
            self.verify_claim(
                claim,
                evidence_by_id,
                solver_facts_text=solver_facts_text,
                require_citation=require_citation,
            )
            for claim in claims
            if claim.strip()
        ]
        entailed = [r.claim for r in results if r.verdict == "ENTAILED"]
        rejected = [r.claim for r in results if r.verdict != "ENTAILED"]
        rate = len(entailed) / max(1, len(results)) if results else 1.0
        return BriefingEntailmentReport(
            results=results,
            entailed_claims=entailed,
            rejected_claims=rejected,
            claim_support_rate=round(rate, 4),
            backend=self.backend_name,
        )
