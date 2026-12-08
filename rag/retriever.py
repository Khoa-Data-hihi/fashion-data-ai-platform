"""Hybrid retrieval over the local indexes: BM25 + cosine similarity (+ an exact-phrase list for multi-word queries) fused with reciprocal-rank fusion (RRF).

Pure and deterministic: ties are broken by id, every hit carries its score components (raw BM25, cosine, the rank in each
list and the fused RRF score). Without embeddings (`embedding_backend: none`) only the BM25 list is fused, and the hit
says so. No SQL, no network at query time except loading the local model once to embed the query.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from . import embed as embed_mod
from . import store

RRF_K = 60
CANDIDATES = 100          # depth of each ranked list before fusion
_TOKEN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(["a", "an", "the", "of", "to", "in", "on", "for", "and", "or", "is", "are", "was", "were", "be", "do", "does", "did", "what", "which", "who", "how", "me", "my", "it", "its", "this", "that", "with", "by", "as", "at", "from", "about", "mean", "means"])


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


def rrf_fuse(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    """Reciprocal-rank fusion: score(id) = sum over lists of 1 / (k + rank), rank starting at 1."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, rid in enumerate(ranking, start=1):
            scores[rid] = scores.get(rid, 0.0) + 1.0 / (k + rank)
    return scores


def order_by_score_then_id(scores: dict[str, float]) -> list[str]:
    """Highest score first; equal scores in ascending id order (deterministic)."""
    return [i for i, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]


@dataclass
class Hit:
    id: str
    score: float
    bm25: float
    bm25_rank: int | None
    cosine: float | None
    cosine_rank: int | None
    index: int
    phrase_rank: int | None = None                     # row position in the index

    def parts(self) -> dict[str, Any]:
        return {"bm25": round(self.bm25, 4), "bm25_rank": self.bm25_rank,
                "cosine": None if self.cosine is None else round(self.cosine, 4), "cosine_rank": self.cosine_rank,
                "phrase_rank": self.phrase_rank}


_SHARED: dict[str, Any] = {}


def shared_embedder() -> Any:
    """ONE embedder per process, shared by every index (loading the model twice costs seconds and memory). None when the
    model cannot be loaded (BM25 only). Reloaded when `embed.get_embedder` is replaced (tests)."""
    factory = embed_mod.get_embedder
    if _SHARED.get("factory") is not factory:
        _SHARED.clear()
        _SHARED["factory"] = factory
        try:
            _SHARED["embedder"] = factory()
        except embed_mod.EmbeddingUnavailable as exc:
            _SHARED["embedder"], _SHARED["error"] = None, str(exc)
    return _SHARED.get("embedder")


@dataclass
class Index:
    name: str
    ids: list[str]
    columns: dict[str, list]
    embeddings: np.ndarray | None
    meta: dict[str, Any]
    bm25: BM25Okapi | None = None
    joined: list[str] = field(default_factory=list)       # token string per row, for exact-phrase matching
    id_rank: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    @property
    def backend(self) -> str:
        return embed_mod.BACKEND if self.embeddings is not None else embed_mod.NO_BACKEND

    def query_vector(self, query: str) -> np.ndarray | None:
        """Embed the query with the same model; None (BM25 only) when the model cannot be loaded now."""
        if self.embeddings is None:
            return None
        embedder = shared_embedder()
        return None if embedder is None else embedder.embed_query(query)


def make_index(name: str, columns: dict[str, list], embeddings: np.ndarray | None, meta: dict[str, Any],
               id_column: str) -> Index:
    ids = [str(i) for i in columns[id_column]]
    texts = [f"{columns.get('title', [''] * len(ids))[i]} {columns['text'][i]}" for i in range(len(ids))]
    tokens = [tokenize(t) for t in texts]
    bm25 = BM25Okapi(tokens) if ids else None
    joined = [" " + " ".join(t) + " " for t in tokens]
    id_rank = np.empty(len(ids), dtype=np.int64)
    id_rank[np.argsort(np.array(ids, dtype=object), kind="stable")] = np.arange(len(ids))
    return Index(name, ids, columns, embeddings, meta, bm25, joined, id_rank)


_CACHE: dict[tuple[str, str, int], Index] = {}


def load_index(name: str, directory: Path | None = None) -> Index | None:
    """None when the parquet file is missing or unreadable. Cached per (file, mtime)."""
    p = store.parquet_path(name, directory)
    if not p.is_file():
        return None
    key = (name, str(p), p.stat().st_mtime_ns)
    if key in _CACHE:
        return _CACHE[key]
    loaded = store.read_table(name, directory)
    if loaded is None:
        return None
    cols, emb = loaded
    meta = store.read_meta(directory).get("corpora", {}).get(name, {})
    if emb is not None and meta.get("embedding_backend") == embed_mod.NO_BACKEND:
        emb = None
    idx = make_index(name, cols, emb, meta, "id" if name == "business" else "article_id")
    for stale in [k for k in _CACHE if k[:2] == key[:2]]:
        _CACHE.pop(stale)
    _CACHE[key] = idx
    return idx


def _rank(scores: np.ndarray, cand: np.ndarray, id_rank: np.ndarray, limit: int) -> np.ndarray:
    """Candidate positions ordered by score descending, ties by ascending id."""
    order = np.lexsort((id_rank[cand], -scores[cand]))
    return cand[order][:limit]


def search(index: Index, query: str, k: int, mask: np.ndarray | None = None,
           query_vec: np.ndarray | None = None, use_embeddings: bool = True) -> list[Hit]:
    """Top-k hits fused by RRF. `mask` (bool per row) restricts candidates (exact filters)."""
    n = len(index.ids)
    if n == 0 or k <= 0:
        return []
    cand = np.arange(n) if mask is None else np.flatnonzero(mask)
    if cand.size == 0:
        return []
    bm = np.zeros(n)
    tokens = tokenize(query)
    if tokens and index.bm25 is not None:
        bm = np.asarray(index.bm25.get_scores(tokens), dtype=float)
    bm_cand = cand[bm[cand] > 0]
    bm_rank = _rank(bm, bm_cand, index.id_rank, CANDIDATES)
    phrase_rank = np.zeros(0, dtype=np.int64)
    if len(tokens) >= 2 and index.joined:                   # exact phrase: the query words appear together, in order
        needle = " " + " ".join(tokens) + " "
        hit = np.array([needle in index.joined[i] for i in cand], dtype=bool)
        phrase_rank = _rank(bm, cand[hit], index.id_rank, CANDIDATES)
    cos = None
    cos_rank = np.zeros(0, dtype=np.int64)
    if use_embeddings and index.embeddings is not None:
        qv = query_vec if query_vec is not None else index.query_vector(query)
        if qv is not None:
            cos = index.embeddings @ qv
            cos_rank = _rank(cos, cand, index.id_rank, CANDIDATES)
    return _fuse(index, bm, cos, bm_rank, cos_rank, phrase_rank, k)


def _fuse(index: Index, bm: np.ndarray, cos: np.ndarray | None, bm_rank: np.ndarray, cos_rank: np.ndarray,
          phrase_rank: np.ndarray, k: int) -> list[Hit]:
    rankings = [[index.ids[i] for i in bm_rank]]
    if cos is not None:
        rankings.append([index.ids[i] for i in cos_rank])
    rankings.append([index.ids[i] for i in phrase_rank])
    fused = rrf_fuse([r for r in rankings if r])
    pos = {i: p for p, i in enumerate(index.ids)}
    bm_pos = {int(i): r for r, i in enumerate(bm_rank, start=1)}
    cos_pos = {int(i): r for r, i in enumerate(cos_rank, start=1)}
    ph_pos = {int(i): r for r, i in enumerate(phrase_rank, start=1)}
    hits = []
    for rid in order_by_score_then_id(fused)[:k]:
        i = pos[rid]
        hits.append(Hit(rid, fused[rid], float(bm[i]), bm_pos.get(i), None if cos is None else float(cos[i]),
                        cos_pos.get(i), i, ph_pos.get(i)))
    return hits


def nearest(index: Index, row: int, k: int) -> list[Hit]:
    """Nearest rows to row `row` by cosine (BM25 over the row's own text when there are no embeddings).
    The row itself is never returned."""
    n = len(index.ids)
    mask = np.ones(n, dtype=bool)
    mask[row] = False
    cand = np.flatnonzero(mask)
    if index.embeddings is not None:
        cos = index.embeddings @ index.embeddings[row]
        rank = _rank(cos, cand, index.id_rank, k)
        return [Hit(index.ids[i], float(cos[i]), 0.0, None, float(cos[i]), r, int(i))
                for r, i in enumerate(rank, start=1)]
    tokens = tokenize(index.columns["text"][row])
    bm = np.asarray(index.bm25.get_scores(tokens), dtype=float) if tokens and index.bm25 else np.zeros(n)
    rank = _rank(bm, cand[bm[cand] > 0], index.id_rank, k)
    return [Hit(index.ids[i], float(bm[i]), float(bm[i]), r, None, None, int(i)) for r, i in enumerate(rank, start=1)]
