"""Semantic catalog: metrics, dimensions, rules, glossary; and metric -> mart -> gold -> silver -> source lineage."""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter

from .. import common
from .platform_info import load_manifest

router = APIRouter(tags=["catalog"])
EXTERNAL = re.compile(r"read_parquet\('([^']+)'\)")


def _metric(spec, m) -> dict[str, Any]:
    return {"id": m.id, "domain": spec.domain, "label": m.label, "kind": m.kind, "formula": m.formula,
            "depends_on": m.depends_on, "additivity": m.additivity, "status": m.status, "description": m.description,
            "unit": m.unit, "owner": m.owner, "percent": m.percent, "numerator": m.numerator, "denominator": m.denominator}


@router.get("/catalog")
def catalog():
    reg = common.ctx().registry
    metrics, dims = [], []
    for spec in reg.specs.values():
        metrics += [_metric(spec, m) for m in spec.metrics.values()]
        dims += [{"id": d.id, "domain": spec.domain, "label": d.label, "values": d.values, "synonyms": d.synonyms,
                  "depends_on": d.depends_on, "in_daily_mart": d.in_daily_mart, "description": d.description}
                 for d in spec.dimensions.values()]
    rules = [{"id": r.id, "name": r.name, "rule": r.rule, "value": r.value, "why": r.why, "status": r.status,
              "confirmed": r.confirmed, "confirm_with": r.confirm_with, "used_by": r.used_by} for r in reg.rules.values()]
    terms = [{"id": t.id, "term": t.term, "definition": t.definition, "synonyms": t.synonyms, "metrics_using": t.metrics_using,
              "rule_refs": t.rule_refs} for t in reg.terms.values()]
    notes = [f"{r['id']} ({r['name']}) is assumed, not confirmed: {r['confirm_with']}" for r in rules if r["confirmed"] is False]
    return common.envelope({"metrics": metrics, "dimensions": dims, "rules": rules, "glossary": terms}, notes)


def _node_index(m: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(n["schema"], n["name"]): n for n in m["nodes"].values() if n.get("resource_type") in ("model", "seed")}


def _upstream_gold(m: dict[str, Any], start: dict[str, Any]) -> list[dict[str, Any]]:
    """Gold models upstream of a mart (transitive through the manifest's parent_map), the mart excluded."""
    seen, stack, out = {start["unique_id"]}, list(m["parent_map"].get(start["unique_id"], [])), []
    while stack:
        uid = stack.pop()
        if uid in seen:
            continue
        seen.add(uid)
        n = m["nodes"].get(uid)
        if n and n.get("resource_type") == "model" and n.get("schema") == "gold":
            if not n["name"].startswith("mart_"):             # the period catalogue mart is not part of the metric's lineage
                out.append(n)
            stack += m["parent_map"].get(uid, [])
    return sorted(out, key=lambda n: n["name"])


def _source_of(m: dict[str, Any], node: dict[str, Any], column: str) -> dict[str, Any]:
    src_col = ((node.get("columns") or {}).get(column) or {}).get("meta", {}).get("source_column")
    for uid in m["parent_map"].get(node["unique_id"], []):
        s = m.get("sources", {}).get(uid)
        if s:
            loc = EXTERNAL.search(str((s.get("meta") or {}).get("external_location") or ""))
            file = loc.group(1).rsplit("/", 1)[-1] if loc else None
            return {"source": f"{s['source_name']}.{s['name']}", "file": file, "column": src_col}
    return {"source": None, "file": None, "column": src_col}


@router.get("/catalog/lineage/{domain}/{metric}")
def lineage(domain: str, metric: str):
    c = common.ctx()
    domain, metric = common.check_ident(domain, "domain", required=True), common.check_ident(metric, "metric", required=True)
    spec = c.registry.specs.get(domain)
    if spec is None:
        raise common.ApiError(404, "unknown_domain", f"Unknown domain {domain!r}.", f"Domains: {sorted(c.registry.specs)}.")
    m = spec.metrics.get(metric)
    if m is None:
        raise common.ApiError(404, "unknown_metric", f"Unknown metric {metric!r} in domain {domain!r}.",
                              f"Metrics: {sorted(spec.metrics)}.")
    man = load_manifest(c.settings.repo_root)
    if man is None:
        raise common.ApiError(503, "manifest_missing", "warehouse/dbt/target/manifest.json is missing.",
                              "Run `uv run dbt parse --project-dir warehouse/dbt`.")
    idx = _node_index(man)
    comps = [spec.metrics[x] for x in (m.numerator, m.denominator) if x] if m.is_ratio else [m]
    components, gold, mart_nodes = [], {}, []
    for p in comps:
        entry = {"metric": p.id, "mart_table": spec.tables.get("period"), "mart_column": p.column,
                 "daily_table": spec.tables.get("daily"), "daily_column": p.daily_column}
        components.append(entry)
    for table in {t for t in (spec.tables.get("period"), spec.tables.get("daily")) if t}:
        schema, name = table.split(".", 1)
        node = idx.get((schema, name))
        if node:
            mart_nodes.append(node)
            for g in _upstream_gold(man, node):
                gold[g["name"]] = {"name": g["name"], "schema": g["schema"], "materialized": (g.get("config") or {}).get("materialized"),
                                   "description": (g.get("description") or "").strip()[:200]}
    silver = []
    for dep in m.depends_on:
        parts = dep.split(".")
        node = idx.get((parts[0], parts[1])) if len(parts) == 3 else None
        col = (node.get("columns") or {}).get(parts[2]) if node else None
        silver.append({"column": dep, "business_name": (col or {}).get("meta", {}).get("business_name"),
                       "definition": ((col or {}).get("description") or "").strip()[:240] or None,
                       "source": _source_of(man, node, parts[2]) if node else None})
    chain = [f"metric {domain}.{m.id}"] + [f"mart {e['mart_table']}.{e['mart_column']}" for e in components if e["mart_column"]] \
        + [f"gold {g}" for g in sorted(gold)] + [f"silver {s['column']}" for s in silver] \
        + [f"source {s['source']['file'] or s['source']['source']}:{s['source']['column']}" for s in silver
           if s["source"] and s["source"]["column"]]
    data = {"metric": _metric(spec, m), "components": components, "gold_models": [gold[k] for k in sorted(gold)],
            "silver_columns": silver, "chain": chain}
    return common.envelope(data, [("Lineage comes from the last data build, generated "
                                   f"{(man.get('metadata') or {}).get('generated_at')}, and the metric definitions.")])
