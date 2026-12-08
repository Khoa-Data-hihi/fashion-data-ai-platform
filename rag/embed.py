"""Local embeddings with fastembed (BAAI/bge-small-en-v1.5, 384 dimensions). No API, no cloud.

`get_embedder()` raises `EmbeddingUnavailable` when the model cannot be loaded (package missing, no network for the first
download, corrupt cache, or `FDP_RAG_BACKEND=none`). Callers catch it and fall back to BM25 only, recording
`embedding_backend: none` in the index metadata: the fallback is explicit, never silent.
"""
from __future__ import annotations

import os

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIM = 384
BACKEND = "fastembed"
NO_BACKEND = "none"


class EmbeddingUnavailable(RuntimeError):
    """The embedding model cannot be used; the message says why."""


def _normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.where(norms == 0, 1.0, norms)


class FastEmbedder:
    backend = BACKEND
    model = MODEL_NAME
    dim = DIM

    def __init__(self, model: str = MODEL_NAME):
        from fastembed import TextEmbedding

        self._m = TextEmbedding(model)

    def embed_documents(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        if not texts:
            return np.zeros((0, DIM), dtype=np.float32)
        return _normalize(np.vstack(list(self._m.embed(texts, batch_size=batch_size))))

    def embed_query(self, query: str) -> np.ndarray:
        return _normalize(np.vstack(list(self._m.query_embed([query]))))[0]


def get_embedder() -> FastEmbedder:
    if (os.environ.get("FDP_RAG_BACKEND") or "").strip().lower() == NO_BACKEND:
        raise EmbeddingUnavailable("embeddings disabled by FDP_RAG_BACKEND=none")
    try:
        return FastEmbedder()
    except Exception as exc:
        raise EmbeddingUnavailable(f"{type(exc).__name__}: {str(exc)[:200]}") from exc
