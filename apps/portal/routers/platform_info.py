"""Platform tab: dbt lineage, test results, definition coverage, data manifest, tool inventory, golden questions, index."""
from __future__ import annotations

import functools
import importlib.util
import inspect
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter

from .. import ask_ai, common

router = APIRouter(tags=["platform"])
DOMAIN_TAGS = ("sales", "customer", "product", "reco")
HASH_PREFIX = 12
MAX_FAILING = 25
MAX_GAPS = 10


# ------------------------------------------------------------------------------------------ manifest (cached by mtime)
@functools.lru_cache(maxsize=2)
def _manifest(path: str, mtime: float) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_manifest(root: Path) -> dict[str, Any] | None:
    p = root / "warehouse" / "dbt" / "target" / "manifest.json"
    return _manifest(str(p), p.stat().st_mtime) if p.is_file() else None


def _layer(node: dict[str, Any]) -> tuple[str, str]:
    """(layer, kind): layer is silver|gold|seed|source; kind is dim|fact|mart|intermediate|staging|seed|source."""
    rtype = node.get("resource_type")
    if rtype == "source":
        return "source", "source"
    if rtype == "seed":
        return "seed", "seed"
    name = node.get("name", "")
    layer = node.get("schema") if node.get("schema") in ("silver", "gold") else "other"
    for prefix, kind in (("dim_", "dim"), ("fact_", "fact"), ("mart_", "mart"), ("int_", "intermediate")):
        if name.startswith(prefix):
            return layer, kind
    return layer, "staging"


def build_lineage(m: dict[str, Any]) -> dict[str, Any]:
    nodes, ids = [], set()
    pool = list(m.get("sources", {}).values()) + [n for n in m.get("nodes", {}).values() if n.get("resource_type") in ("model", "seed")]
    for n in pool:
        if "_macro_selftest" in (n.get("fqn") or []) or n.get("schema") == "selftest":
            continue
        layer, kind = _layer(n)
        tags = [t for t in (n.get("tags") or [])]
        label = f"{n['source_name']}.{n['name']}" if n["resource_type"] == "source" else n["name"]
        nodes.append({"id": n["unique_id"], "label": label, "resource_type": n["resource_type"], "layer": layer, "kind": kind,
                      "tags": tags, "domain": next((t for t in tags if t in DOMAIN_TAGS), None),
                      "materialized": (n.get("config") or {}).get("materialized"),
                      "schema": n.get("schema")})
        ids.add(n["unique_id"])
    edges = [{"source": p, "target": child} for child, parents in m.get("parent_map", {}).items() if child in ids
             for p in parents if p in ids]
    return {"nodes": sorted(nodes, key=lambda x: (x["layer"], x["label"])), "edges": sorted(edges, key=lambda e: (e["source"], e["target"])),
            "counts": dict(Counter(n["layer"] for n in nodes))}


# ------------------------------------------------------------------------------------------ tests
def build_test_summary(rr: dict[str, Any]) -> dict[str, Any]:
    results = rr.get("results", [])
    tests = [r for r in results if str(r.get("unique_id", "")).startswith(("test.", "unit_test."))]
    bad = [r for r in results if r.get("status") in ("fail", "error")]
    warn = [r for r in results if r.get("status") == "warn"]

    def item(r):
        return {"unique_id": r["unique_id"], "name": r["unique_id"].split(".")[2] if r["unique_id"].count(".") >= 2 else r["unique_id"],
                "status": r["status"], "message": (r.get("message") or "")[:200]}
    return {"generated_at": (rr.get("metadata") or {}).get("generated_at"), "elapsed_seconds": rr.get("elapsed_time"),
            "command": (rr.get("args") or {}).get("which"),
            "by_status": dict(Counter(r.get("status") for r in results)),
            "tests": {"total": len(tests), "by_status": dict(Counter(r.get("status") for r in tests))},
            "failing": [item(r) for r in bad[:MAX_FAILING]], "failing_count": len(bad),
            "warnings": [item(r) for r in warn[:MAX_FAILING]], "warnings_count": len(warn)}


def _check_definitions_module(root: Path):
    p = root / "scripts" / "check_definitions.py"
    if not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location("fdp_check_definitions", p)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:                                   # noqa: BLE001
        return None
    return mod


def definition_coverage(m: dict[str, Any], root: Path) -> dict[str, Any]:
    mod = _check_definitions_module(root)
    if mod is not None:
        checks, gaps = mod.find_gaps(m)
        scoped = mod.scoped_nodes(m)
        source = "scripts/check_definitions.py"
    else:                                               # fallback: description present on every documented column
        scoped = [n for n in m.get("nodes", {}).values() if n.get("resource_type") in ("model", "seed")]
        gaps = [f"{n['name']}.{c}: description missing" for n in scoped for c, v in (n.get("columns") or {}).items()
                if not (v.get("description") or "").strip()]
        checks = sum(len(n.get("columns") or {}) for n in scoped)
        source = "computed from the manifest (check_definitions.py not importable)"
    pct = round(100.0 * (checks - len(gaps)) / checks, 1) if checks else None
    return {"source": source, "models_in_scope": len(scoped), "columns_in_scope": sum(len(n.get("columns") or {}) for n in scoped),
            "checks": checks, "gaps": len(gaps), "coverage_pct": pct, "first_gaps": gaps[:MAX_GAPS],
            "manifest_generated_at": (m.get("metadata") or {}).get("generated_at")}


# ------------------------------------------------------------------------------------------ data manifest, tools, evals, index
def data_manifest(root: Path) -> dict[str, Any] | None:
    for rel in ("warehouse/data/snapshot.json", "warehouse/data/sample/sample_manifest.json"):
        p = root / rel
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            files = []
            for name, f in (raw.get("files") or {}).items():
                f = f if isinstance(f, dict) else {}
                digest = str(f.get("sha256") or f.get("sha") or "")
                files.append({"file": name, "rows": f.get("rows"), "bytes": f.get("bytes"), "hash_prefix": digest[:HASH_PREFIX] or None})
            return {"source": rel, "synthetic": raw.get("synthetic"), "contains_real_hm_data": raw.get("contains_real_hm_data"),
                    "generator": raw.get("generator"), "date_range": raw.get("date_range"),
                    "row_counts": raw.get("row_counts"), "files": files}
    return None


def tool_inventory() -> list[dict[str, str]]:
    out = []
    for name, fn in ask_ai.default_registry().items():
        doc = (inspect.getdoc(fn) or "").strip().replace("\n", " ")
        first = re.split(r"(?<=[.:])\s", doc, maxsplit=1)[0]
        out.append({"name": name, "description": first[:220]})
    return out


def golden_counts(root: Path) -> dict[str, Any]:
    files = []
    for p in sorted((root / "evals").glob("**/golden_questions.yml")):
        try:
            raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            n = len(raw.get("questions") or []) if isinstance(raw, dict) else 0
        except (OSError, yaml.YAMLError):
            n = -1
        files.append({"file": p.relative_to(root).as_posix(), "area": p.parent.name, "questions": n})
    return {"files": files, "total": sum(max(f["questions"], 0) for f in files)}


def index_status(root: Path) -> dict[str, Any]:
    from rag import store

    try:
        meta = store.read_meta()
    except Exception:                                   # noqa: BLE001
        meta = {}
    if not meta:
        return {"present": False, "hint": "Build the search indexes with `uv run python -m rag.build_index`."}
    return {"present": True, "built_at": meta.get("built_at"), "embedding_backend": meta.get("embedding_backend"),
            "embedding_model": meta.get("embedding_model"),
            "corpora": {k: {"count": v.get("count"), "built_at": v.get("built_at"), "embedding_backend": v.get("embedding_backend")}
                        for k, v in (meta.get("corpora") or {}).items()}}


@router.get("/platform")
def platform_overview():
    root = common.repo_root()
    m = load_manifest(root)
    caveats = []
    rr_path = root / "warehouse" / "dbt" / "target" / "run_results.json"
    if m is None:
        caveats.append("The data build summary is missing, so lineage and coverage are not shown.")
    tests = None
    if rr_path.is_file():
        tests = build_test_summary(json.loads(rr_path.read_text(encoding="utf-8")))
    else:
        caveats.append("The latest data test results are missing, so test counts are not shown.")
    data = {
        "lineage": build_lineage(m) if m else None,
        "tests": tests,
        "definitions": definition_coverage(m, root) if m else None,
        "data_manifest": data_manifest(root),
        "tools": tool_inventory(),
        "golden_questions": golden_counts(root),
        "index": index_status(root),
    }
    return common.envelope(data, caveats)
