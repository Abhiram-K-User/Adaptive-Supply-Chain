"""
Neural Dense Embedding & Cross-Encoder Grading Backends for Agentic RAG (Workstream 1).

Uses SentenceTransformer bi-encoders (BAAI/bge-small-en-v1.5) for vector search and
CrossEncoder rerankers/graders (cross-encoder/ms-marco-MiniLM-L-6-v2) when installed and
not running inside offline/unit-test isolation. Falls back gracefully if weights cannot load.
"""

from __future__ import annotations

import logging
import math
import os
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_EMBED_MODEL = os.environ.get("ASCI_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
DEFAULT_CROSS_ENCODER_MODEL = os.environ.get(
    "ASCI_CROSS_ENCODER_MODEL",
    "cross-encoder/ms-marco-MiniLM-L-6-v2",
)

_EMBED_CACHE: dict[tuple[str, str], Any] = {}
_RERANK_CACHE: dict[tuple[str, str], Any] = {}


def _resolve_device(device: str | None = None) -> str:
    env_dev = (device or os.environ.get("ASCI_DEVICE") or "auto").strip().lower()
    if env_dev != "auto":
        return env_dev
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def neural_rag_allowed(override_mode: str | None = None) -> bool:
    """
    Determine whether neural embeddings / cross-encoder grading should activate automatically.
    Respects ASCI_OFFLINE=1, ASCI_VECTOR_ENCODER=hashed|neural|auto, and PYTEST_CURRENT_TEST isolation.
    """
    mode = (override_mode or os.environ.get("ASCI_VECTOR_ENCODER", "auto")).strip().lower()
    if mode == "hashed":
        return False
    if os.environ.get("ASCI_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
        return False
    if "PYTEST_CURRENT_TEST" in os.environ and mode != "neural":
        return False
    try:
        import sentence_transformers  # noqa: F401

        return True
    except ImportError:
        return False


class SentenceTransformerEncoder:
    """
    Normalized dense bi-encoder backed by `sentence-transformers` (GPU if available, else CPU).
    Matches `EmbeddingBackend` protocol for drop-in use inside `SemanticVectorStore`.
    """

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
    ) -> None:
        self.model_name = model_name or os.environ.get("ASCI_EMBED_MODEL") or DEFAULT_EMBED_MODEL
        self.device = _resolve_device(device)
        key = (self.model_name, self.device)
        if key not in _EMBED_CACHE:
            from sentence_transformers import SentenceTransformer

            _EMBED_CACHE[key] = SentenceTransformer(self.model_name, device=self.device)
        self._model = _EMBED_CACHE[key]
        dim_fn = getattr(self._model, "get_embedding_dimension", None) or self._model.get_sentence_embedding_dimension
        dim_val = dim_fn()
        self._dim = int(dim_val or 384)

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def name(self) -> str:
        return f"sentence-transformers:{self.model_name}"

    def encode(self, texts: list[str]) -> np.ndarray:
        """Encode strings into L2-normalized float32 embeddings of shape `(len(texts), dim)`."""
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32)
        arr = self._model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(arr, dtype=np.float32)


class CrossEncoderGrader:
    """
    Neural Cross-Encoder `(query, passage)` scorer mapping raw logits via sigmoid into `[0, 1]`.
    """

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
    ) -> None:
        self.model_name = model_name or os.environ.get("ASCI_CROSS_ENCODER_MODEL") or DEFAULT_CROSS_ENCODER_MODEL
        self.device = _resolve_device(device)
        key = (self.model_name, self.device)
        if key not in _RERANK_CACHE:
            from sentence_transformers import CrossEncoder

            _RERANK_CACHE[key] = CrossEncoder(self.model_name, device=self.device)
        self._model = _RERANK_CACHE[key]

    @property
    def name(self) -> str:
        return f"cross-encoder:{self.model_name}"

    @staticmethod
    def _sigmoid(logit: float) -> float:
        clamped = max(-20.0, min(20.0, float(logit)))
        return 1.0 / (1.0 + math.exp(-clamped))

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        """Score `(query, passage)` pairs with normalized `[0.0, 1.0]` relevance scores."""
        if not passages:
            return []
        pairs = [(query, p) for p in passages]
        raw_scores = self._model.predict(pairs, show_progress_bar=False)
        return [round(self._sigmoid(float(s)), 4) for s in raw_scores]
