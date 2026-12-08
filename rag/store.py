"""Index files on disk: `business.parquet`, `products.parquet`, `meta.json` under `var/rag/` (or `FDP_RAG_DIR`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .embed import DIM

CORPORA = ("business", "products")
CODE_VERSION = "1"        # bump when chunking or text construction changes: forces a re-embed


def repo_root() -> Path:
    from fdp_mcp.env import find_repo_root

    return find_repo_root()


def rag_dir() -> Path:
    env = (os.environ.get("FDP_RAG_DIR") or "").strip()
    return Path(env) if env else repo_root() / "var" / "rag"


def parquet_path(name: str, directory: Path | None = None) -> Path:
    return (directory or rag_dir()) / f"{name}.parquet"


def meta_path(directory: Path | None = None) -> Path:
    return (directory or rag_dir()) / "meta.json"


def read_meta(directory: Path | None = None) -> dict[str, Any]:
    p = meta_path(directory)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_meta(meta: dict[str, Any], directory: Path | None = None) -> None:
    p = meta_path(directory)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


def stage_table(name: str, columns: dict[str, list], embeddings: np.ndarray | None,
                directory: Path | None = None) -> tuple[Path, Path]:
    """Write a table to a temp file NEXT TO its final path (same filesystem, so `os.replace` is atomic). Returns
    (temp, final); nothing is visible to readers until `commit` replaces the final file."""
    data = dict(columns)
    arrays = {k: pa.array(v) for k, v in data.items()}
    if embeddings is not None:
        flat = pa.array(np.ascontiguousarray(embeddings, dtype=np.float32).reshape(-1))
        arrays["embedding"] = pa.FixedSizeListArray.from_arrays(flat, DIM)
    p = parquet_path(name, directory)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".parquet.tmp")
    pq.write_table(pa.table(arrays), tmp)
    return tmp, p


def write_table(name: str, columns: dict[str, list], embeddings: np.ndarray | None, directory: Path | None = None) -> Path:
    tmp, p = stage_table(name, columns, embeddings, directory)
    os.replace(tmp, p)
    return p


def discard(staged: list[tuple[Path, Path]]) -> None:
    for tmp, _final in staged:
        tmp.unlink(missing_ok=True)


def commit(staged: list[tuple[Path, Path]], meta: dict[str, Any], directory: Path | None = None) -> None:
    """Publish staged tables, then meta.json LAST (each step an atomic `os.replace`). A crash before the first replace
    leaves the previous index untouched; a crash between replaces leaves new parquet files with the old meta, which
    readers detect (the meta `corpus_hash` / `count` no longer describe the data) and report as out of date. Temp files
    are removed on failure."""
    try:
        for tmp, final in staged:
            os.replace(tmp, final)
        write_meta(meta, directory)
    finally:
        discard(staged)
        meta_path(directory).with_suffix(".json.tmp").unlink(missing_ok=True)


def read_table(name: str, directory: Path | None = None) -> tuple[dict[str, list], np.ndarray | None] | None:
    p = parquet_path(name, directory)
    if not p.is_file():
        return None
    try:
        t = pq.read_table(p)
    except (OSError, pa.ArrowException):
        return None
    emb = None
    if "embedding" in t.column_names:
        col = t.column("embedding").combine_chunks()
        emb = col.values.to_numpy(zero_copy_only=False).astype(np.float32).reshape(len(t), DIM)
    cols = {c: t.column(c).to_pylist() for c in t.column_names if c != "embedding"}
    return cols, emb
