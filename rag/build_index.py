"""Build the two local search indexes.

    uv run python -m rag.build_index [--only business|products] [--db PATH]

Outputs `business.parquet`, `products.parquet` and `meta.json` in `var/rag/` (override: env `FDP_RAG_DIR`). Incremental:
a chunk whose text hash is unchanged keeps its stored embedding, so only new or edited text is embedded. When the
embedding model cannot be loaded the build still succeeds as BM25-only and records `embedding_backend: none`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import corpus, store
from . import embed as embed_mod

BATCH = 64


def _now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Embedder:
    """Lazy, once per run; remembers why it is unavailable."""

    def __init__(self) -> None:
        self.obj: Any = None
        self.reason: str | None = None
        self.tried = False

    def get(self) -> Any:
        if not self.tried:
            self.tried = True
            try:
                self.obj = embed_mod.get_embedder()
            except embed_mod.EmbeddingUnavailable as exc:
                self.reason = str(exc)
        return self.obj


def _previous(name: str, directory: Path, meta: dict[str, Any]) -> dict[str, np.ndarray]:
    """hash -> embedding of the previous build of this corpus (empty when absent or built without embeddings)."""
    prev = meta.get("corpora", {}).get(name, {})
    if prev.get("embedding_backend") != embed_mod.BACKEND or prev.get("embedding_model") != embed_mod.MODEL_NAME:
        return {}
    if prev.get("code_version") != store.CODE_VERSION:
        return {}
    loaded = store.read_table(name, directory)
    if not loaded or loaded[1] is None:
        return {}
    cols, emb = loaded
    return {h: emb[i] for i, h in enumerate(cols["text_hash"])}


def _embed_rows(name: str, texts: list[str], hashes: list[str], directory: Path, meta: dict[str, Any],
                emb: _Embedder, log) -> tuple[np.ndarray | None, dict[str, Any]]:
    reuse = _previous(name, directory, meta)
    missing = [i for i, h in enumerate(hashes) if h not in reuse]
    info: dict[str, Any] = {"reused": len(texts) - len(missing), "embedded": 0}
    if not missing:
        info.update(embedding_backend=embed_mod.BACKEND, embedding_model=embed_mod.MODEL_NAME)
        return np.vstack([reuse[h] for h in hashes]) if texts else np.zeros((0, embed_mod.DIM), np.float32), info
    embedder = emb.get()
    if embedder is None:
        log(f"[{name}] embedding model unavailable ({emb.reason}); building BM25-only, embedding_backend: none")
        info.update(embedding_backend=embed_mod.NO_BACKEND, embedding_model=None, reused=0,
                    embedding_error=emb.reason)
        return None, info
    t0 = time.perf_counter()
    new: dict[int, np.ndarray] = {}
    for start in range(0, len(missing), BATCH * 8):
        idx = missing[start:start + BATCH * 8]
        vecs = embedder.embed_documents([texts[i] for i in idx], batch_size=BATCH)
        for i, v in zip(idx, vecs, strict=True):
            new[i] = v
        done = min(start + BATCH * 8, len(missing))
        if len(missing) > 2000 and done % 4096 < BATCH * 8:
            log(f"[{name}] embedded {done}/{len(missing)}")
    info.update(embedded=len(missing), embed_seconds=round(time.perf_counter() - t0, 2),
                embedding_backend=embed_mod.BACKEND, embedding_model=embed_mod.MODEL_NAME)
    return np.vstack([new[i] if i in new else reuse[h] for i, h in enumerate(hashes)]), info


def _write(name: str, columns: dict[str, list], vectors: np.ndarray | None, directory: Path,
           staged: list[tuple[Path, Path]] | None) -> None:
    """Stage the table (temp file) when the caller commits later; write it at once otherwise (direct callers)."""
    if staged is None:
        store.write_table(name, columns, vectors, directory)
    else:
        staged.append(store.stage_table(name, columns, vectors, directory))


def build_business(root: Path, directory: Path, meta: dict[str, Any], emb: _Embedder, log,
                   staged: list[tuple[Path, Path]] | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    chunks = corpus.load_business_chunks(root)
    hashes = [corpus.text_hash(f"{c.title}\n{c.text}") for c in chunks]
    texts = [f"{c.title}\n{c.text}" for c in chunks]
    vectors, info = _embed_rows("business", texts, hashes, directory, meta, emb, log)
    _write("business", {
        "id": [c.id for c in chunks], "kind": [c.kind for c in chunks], "source": [c.source for c in chunks],
        "title": [c.title for c in chunks], "text": [c.text for c in chunks], "text_hash": hashes}, vectors, directory, staged)
    by_kind = {k: sum(1 for c in chunks if c.kind == k) for k in corpus.KINDS}
    return {"count": len(chunks), "by_kind": {k: v for k, v in by_kind.items() if v},
            "corpus_hash": corpus.business_corpus_hash(chunks), "code_version": store.CODE_VERSION,
            "built_at": _now(), "seconds": round(time.perf_counter() - t0, 2), **info}


def build_products(db_path: Path, directory: Path, meta: dict[str, Any], emb: _Embedder, log,
                   staged: list[tuple[Path, Path]] | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    if not Path(db_path).is_file():
        raise FileNotFoundError(f"DuckDB file not found: {db_path}. Build it with dbt or pass --db PATH.")
    docs = corpus.load_product_docs(db_path)
    hashes = [corpus.text_hash(d["text"]) for d in docs]
    vectors, info = _embed_rows("products", [d["text"] for d in docs], hashes, directory, meta, emb, log)
    cols = ["article_id", "prod_name", "product_type", "product_group", "index_group", "garment_group", "department",
            "colour_group", "perceived_colour", "text"]
    _write("products", {**{c: [d[c] for d in docs] for c in cols}, "text_hash": hashes}, vectors, directory, staged)
    return {"count": len(docs), "corpus_hash": corpus.product_fingerprint(db_path), "code_version": store.CODE_VERSION,
            "built_at": _now(), "seconds": round(time.perf_counter() - t0, 2), **info}


def build(only: str | None = None, db_path: Path | None = None, root: Path | None = None,
          directory: Path | None = None, log=print) -> dict[str, Any]:
    root = Path(root) if root else store.repo_root()
    directory = Path(directory) if directory else store.rag_dir()
    if only not in (None, *store.CORPORA):
        raise ValueError(f"--only must be one of {store.CORPORA}, got {only!r}")
    if db_path is None:
        from fdp_mcp.env import load_settings

        db_path = load_settings(root).duckdb_path
    meta = store.read_meta(directory)
    meta.setdefault("corpora", {})
    emb = _Embedder()
    wanted = [only] if only else list(store.CORPORA)
    staged: list[tuple[Path, Path]] = []                        # temp files; nothing is visible until the final commit
    try:
        for name in wanted:
            log(f"[{name}] building ...")
            if name == "business":
                meta["corpora"][name] = build_business(root, directory, meta, emb, log, staged)
            else:
                meta["corpora"][name] = build_products(Path(db_path), directory, meta, emb, log, staged)
            c = meta["corpora"][name]
            log(f"[{name}] {c['count']} rows, backend={c['embedding_backend']}, reused={c['reused']}, "
                f"embedded={c['embedded']}, {c['seconds']}s")
    except BaseException:
        store.discard(staged)
        raise
    backends = {c["embedding_backend"] for c in meta["corpora"].values()}
    meta["embedding_backend"] = backends.pop() if len(backends) == 1 else "mixed"
    meta["embedding_model"] = embed_mod.MODEL_NAME if meta["embedding_backend"] == embed_mod.BACKEND else None
    meta["built_at"] = _now()
    meta["code_version"] = store.CODE_VERSION
    store.commit(staged, meta, directory)                       # parquet files, then meta.json last (atomic replaces)
    return meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the local business and product search indexes.")
    ap.add_argument("--only", choices=store.CORPORA, default=None)
    ap.add_argument("--db", type=Path, default=None, help="DuckDB file (read-only); default: the configured warehouse")
    args = ap.parse_args(argv)
    t0 = time.perf_counter()
    try:
        meta = build(args.only, args.db)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"done in {time.perf_counter() - t0:.1f}s; embedding_backend={meta['embedding_backend']}; "
          f"output {store.rag_dir()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
