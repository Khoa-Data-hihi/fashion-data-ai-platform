"""Search tools over the local RAG indexes (`rag/`): `search_knowledge`, `search_articles`, `similar_articles`.

No SQL is built here: the indexes are Parquet files in `var/rag/` (or `FDP_RAG_DIR`) read by `rag.retriever`; query text
only reaches BM25 tokenisation and the local embedding model. Filters are exact and validated against the catalogue held
in the product index. Results are chunk or article attributes, never transaction or customer rows. Every result carries
`index_status` (backend, built_at, corpus counts, and a warning when the index is missing or older than its source).
"""
from __future__ import annotations

import difflib
import os
import re
from typing import Any

import numpy as np

from rag import corpus as rag_corpus
from rag import embed as rag_embed
from rag import retriever as rr
from rag import store as rag_store

from .tools import FdpError

BUILD_HINT = "Build it with `uv run python -m rag.build_index` (add `--only business` or `--only products`)."
MAX_QUERY_CHARS = 500
MAX_K_KNOWLEDGE = 20
MAX_K_ARTICLES = 50
SNIPPET_CHARS = 400
FILTER_KEYS = {"index_group": "index_group", "product_group": "product_group", "product_type": "product_type",
               "colour_group": "colour_group"}
ARTICLE_ID_RE = re.compile(r"^\d{1,12}$")
ARTICLE_ID_LEN = 10
ATTRS = ("prod_name", "product_type", "product_group", "index_group", "garment_group", "department", "colour_group",
         "perceived_colour")
OUT_NAMES = {"prod_name": "product_name"}


# ------------------------------------------------------------------------------------------ validation
def max_rows() -> int:
    raw = (os.environ.get("FDP_MAX_ROWS") or "").strip()
    return max(1, min(int(raw), 300)) if raw.isdigit() else 300


def validate_query(query: Any) -> str:
    if not isinstance(query, str) or not query.strip():
        raise FdpError("query must be a non-empty string, e.g. 'what does active customer mean'.")
    q = " ".join(query.split())
    if len(q) > MAX_QUERY_CHARS:
        raise FdpError(f"query is too long ({len(q)} characters, at most {MAX_QUERY_CHARS}): shorten it to the key words.")
    return q


def validate_k(k: Any, cap: int) -> int:
    if isinstance(k, bool) or not isinstance(k, int):
        raise FdpError(f"k must be an integer between 1 and {cap}, got {k!r}.")
    limit = min(cap, max_rows())
    if not 1 <= k <= limit:
        raise FdpError(f"k must be between 1 and {limit} (tool maximum {cap}, FDP_MAX_ROWS={max_rows()}), got {k}.")
    return k


def normalize_article_id(value: Any) -> tuple[str, bool]:
    """(10-character id, was_padded). article_id is text with a leading zero: a short digit string is zero-padded."""
    if not isinstance(value, str) and not (isinstance(value, int) and not isinstance(value, bool)):
        raise FdpError("article_id must be a string of digits such as '0108775015' (10 characters, leading zero kept).")
    s = str(value).strip()
    if not ARTICLE_ID_RE.match(s):
        raise FdpError(f"article_id must contain only digits and be at most 12 characters, got {s[:20]!r}. "
                       "Find ids with search_articles.")
    if len(s) < ARTICLE_ID_LEN:
        return s.zfill(ARTICLE_ID_LEN), True
    return s, False


def snippet(text: str, query: str, limit: int = SNIPPET_CHARS) -> str:
    """At most `limit` characters, starting near the first query word found in the text."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    low = text.lower()
    pos = min((p for p in (low.find(t) for t in rr.tokenize(query)) if p >= 0), default=0)
    start = max(0, pos - 60)
    if start:
        start = (text.rfind(" ", 0, start) + 1) or start
    body = text[start:start + limit - 2]
    if start + limit - 2 < len(text) and " " in body:
        body = body[:body.rfind(" ")]
    return (("..." if start else "") + body + "...")[:limit]


# ------------------------------------------------------------------------------------------ status
def _status(name: str, idx: rr.Index | None, current: str | None) -> dict[str, Any]:
    if idx is None:
        return {"index": name, "status": "missing", "backend": None, "built_at": None, "count": 0,
                "warning": f"The {name} index has not been built. {BUILD_HINT}"}
    m = idx.meta
    status = {"index": name, "status": "ok", "backend": idx.backend, "model": m.get("embedding_model"),
              "built_at": m.get("built_at"), "count": len(idx.ids), "corpus_hash": m.get("corpus_hash")}
    warnings = []
    if current is not None and m.get("corpus_hash") != current:
        status["status"] = "stale"
        warnings.append(f"The {name} index is out of date: its source changed since {m.get('built_at')}. {BUILD_HINT}")
    if m.get("count") not in (None, len(idx.ids)):
        status["status"] = "stale"
        warnings.append(f"The {name} index files are inconsistent (meta.json says {m.get('count')} rows, the data file has "
                        f"{len(idx.ids)}): a build was interrupted. {BUILD_HINT}")
    if m.get("code_version") not in (None, rag_store.CODE_VERSION):
        status["status"] = "stale"
        warnings.append(f"The {name} index was built by an older chunking version. {BUILD_HINT}")
    if idx.backend == rag_embed.NO_BACKEND:
        warnings.append("embedding_backend is none: results use BM25 keyword matching only (no semantic matching)"
                        + (f" because {m['embedding_error']}" if m.get("embedding_error") else "")
                        + ". Rebuild with network access to enable embeddings.")
    if warnings:
        status["warning"] = " ".join(warnings)
    return status


def _current_hash(name: str) -> str | None:
    try:
        root = rag_store.repo_root()
        if name == "business":
            return rag_corpus.current_business_hash(root)
        from .env import load_settings

        return rag_corpus.product_fingerprint(load_settings(root).duckdb_path)
    except Exception:                                  # noqa: BLE001 - the status check must never break a search
        return None


def _missing(name: str, query: str | None = None) -> dict[str, Any]:
    st = _status(name, None, None)
    return {"query": query, "results": [], "row_count": 0, "index_status": st, "notes": [st["warning"]]}


def _query_notes(idx: rr.Index, query_vec: Any) -> list[str]:
    notes = []
    if idx.backend == rag_embed.NO_BACKEND:
        notes.append("BM25 keyword matching only (embedding_backend: none): synonyms and paraphrases are not matched.")
    elif query_vec is None:
        notes.append("The embedding model could not be loaded for this query: results are BM25 only.")
    return notes


# ------------------------------------------------------------------------------------------ search_knowledge
def search_knowledge(query: str, k: int = 5, kind: str | None = None) -> dict[str, Any]:
    q = validate_query(query)
    k = validate_k(k, MAX_K_KNOWLEDGE)
    if kind is not None and kind not in rag_corpus.KINDS:
        raise FdpError(f"Unknown kind {kind!r}. Valid kinds: {list(rag_corpus.KINDS)}. Omit kind to search everything.")
    idx = rr.load_index("business")
    if idx is None:
        return _missing("business", q)
    mask = None if kind is None else np.array([x == kind for x in idx.columns["kind"]], dtype=bool)
    qv = idx.query_vector(q)
    hits = rr.search(idx, q, k, mask=mask, query_vec=qv)
    results = [{"id": h.id, "kind": idx.columns["kind"][h.index], "source": idx.columns["source"][h.index],
                "title": idx.columns["title"][h.index], "snippet": snippet(idx.columns["text"][h.index], q),
                "score": round(h.score, 6), "score_parts": h.parts()} for h in hits]
    notes = _query_notes(idx, qv)
    if not results:
        notes.append("No chunk matched. Try other words, drop the kind filter, or use explain_metric / "
                     "get_business_rules for an exact id.")
    return {"query": q, "kind": kind, "k": k, "results": results, "row_count": len(results),
            "index_status": _status("business", idx, _current_hash("business")),
            "notes": notes + ["Chunks are definitions and documents; cite `source`. For numbers use query_metrics."]}


# ------------------------------------------------------------------------------------------ search_articles
def catalogue(idx: rr.Index) -> dict[str, list[str]]:
    return {key: sorted({v for v in idx.columns[col] if v}) for key, col in FILTER_KEYS.items()}


def validate_filters(filters: Any, cat: dict[str, list[str]]) -> dict[str, list[str]]:
    """{filter: [canonical catalogue values]}; values are matched case-insensitively, unknown ones are refused."""
    if filters is None:
        return {}
    if not isinstance(filters, dict):
        raise FdpError(f"filters must be an object like {{'product_type': 'Dress'}}; valid keys: {sorted(FILTER_KEYS)}.")
    out: dict[str, list[str]] = {}
    for key, raw in filters.items():
        if key not in FILTER_KEYS:
            raise FdpError(f"Unknown filter {key!r}. Valid filters: {sorted(FILTER_KEYS)}.")
        vals = raw if isinstance(raw, (list, tuple)) else [raw]
        if not vals or not all(isinstance(v, str) and v.strip() for v in vals):
            raise FdpError(f"Filter {key!r} needs one value or a list of values (text), got {raw!r}.")
        lower = {v.lower(): v for v in cat[key]}
        canon = []
        for v in vals:
            hit = lower.get(v.strip().lower())
            if hit is None:
                near = difflib.get_close_matches(v.strip().lower(), list(lower), n=5, cutoff=0.5)
                shown = [lower[n] for n in near] or cat[key][:30]
                raise FdpError(f"Unknown {key} {v!r}. {'Closest' if near else 'Valid (first 30)'}: {shown}. "
                               f"{len(cat[key])} values exist; values are exact (case-insensitive).")
            canon.append(hit)
        out[key] = sorted(set(canon))
    return out


def article_row(idx: rr.Index, i: int) -> dict[str, Any]:
    row = {"article_id": idx.ids[i]}
    for a in ATTRS:
        row[OUT_NAMES.get(a, a)] = idx.columns[a][i]
    return row


def search_articles(query: str, filters: dict[str, Any] | None = None, k: int = 10) -> dict[str, Any]:
    q = validate_query(query)
    k = validate_k(k, MAX_K_ARTICLES)
    idx = rr.load_index("products")
    if idx is None:
        return _missing("products", q)
    flt = validate_filters(filters, catalogue(idx))
    mask = np.ones(len(idx.ids), dtype=bool)
    for key, vals in flt.items():
        mask &= np.isin(np.array(idx.columns[FILTER_KEYS[key]], dtype=object), vals)
    qv = idx.query_vector(q)
    hits = rr.search(idx, q, k, mask=mask, query_vec=qv)
    results = [{**article_row(idx, h.index), "score": round(h.score, 6), "score_parts": h.parts()} for h in hits]
    notes = _query_notes(idx, qv)
    if flt and not results:
        notes.append("No article matches this query with these filters: loosen a filter or change the words.")
    return {"query": q, "filters": flt, "k": k, "matching_articles": int(mask.sum()), "results": results,
            "row_count": len(results), "index_status": _status("products", idx, _current_hash("products")),
            "notes": notes + ["Attributes only (no images). article_id is text. For sales or counts use query_metrics."]}


# ------------------------------------------------------------------------------------------ similar_articles
def similar_articles(article_id: str, k: int = 10) -> dict[str, Any]:
    aid, padded = normalize_article_id(article_id)
    k = validate_k(k, MAX_K_ARTICLES)
    idx = rr.load_index("products")
    if idx is None:
        return {**_missing("products"), "article_id": aid}
    try:
        row = idx.ids.index(aid)
    except ValueError:
        raise FdpError(f"article_id {aid!r} is not in the product catalogue ({len(idx.ids)} articles). Check it is the "
                       "10-character id with its leading zero, or find ids with search_articles.") from None
    hits = rr.nearest(idx, row, k)
    results = [{**article_row(idx, h.index), "score": round(h.score, 6), "score_parts": h.parts()} for h in hits]
    notes = ["Nearest articles by text embedding of name, attributes and description; the article itself is excluded."
             if idx.backend == rag_embed.BACKEND else
             "BM25 keyword similarity on the article text (embedding_backend: none); the article itself is excluded."]
    if padded:
        notes.append(f"article_id was zero-padded to {aid} (ids are 10-character text with a leading zero).")
    return {"article_id": aid, "article": article_row(idx, row), "k": k, "results": results, "row_count": len(results),
            "index_status": _status("products", idx, _current_hash("products")),
            "notes": notes + ["Attributes only (no images)."]}
