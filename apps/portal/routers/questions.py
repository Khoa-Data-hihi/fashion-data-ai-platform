"""Question board: question trees and analyze_rca run along a tree."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from fdp_mcp import analysis

from .. import common

router = APIRouter(tags=["questions"])
PERIOD_TYPES = ("week", "month")
PREFERRED = "sales"


def domain_for_tree(reg, tree) -> str | None:
    """The domain whose spec holds the root metric AND every branch dimension (sales first)."""
    order = sorted(reg.specs, key=lambda d: (d != PREFERRED, d))
    hosts = [d for d in order if tree.root_metric in reg.specs[d].metrics]
    for d in hosts:
        if all(isinstance(b, dict) and b.get("by") in reg.specs[d].dimensions for b in tree.branches):
            return d
    return hosts[0] if hosts else None


def _tree(reg, t) -> dict[str, Any]:
    dom = domain_for_tree(reg, t)
    spec = reg.specs.get(dom) if dom else None
    runnable = bool(spec and spec.has_daily)
    return {"id": t.id, "question": t.question, "root_metric": t.root_metric, "domain": dom, "decompose": t.decompose,
            "branches": [{"by": b.get("by"), "question": b.get("question")} for b in t.branches if isinstance(b, dict)],
            "stop_when": t.stop_when, "runnable": runnable,
            "reason": None if runnable else f"domain {dom!r} has no daily grain: analyze_rca does not run on it"}


@router.get("/questions/trees")
def trees():
    reg = common.ctx().registry
    return common.envelope({"trees": [_tree(reg, t) for t in reg.trees.values()]},
                           ["Question trees are descriptive: they show which segments moved, not why."])


@router.get("/questions/run")
def run(tree: str = Query(...), p1: str | None = Query(None), p2: str | None = Query(None),
        period_type: str = Query("week")):
    tree_id = common.check_ident(tree, "tree", required=True)
    ptype = (period_type or "").lower()
    if ptype not in PERIOD_TYPES:
        raise common.ApiError(400, "invalid_input", f"period_type must be one of {list(PERIOD_TYPES)}.")
    reg = common.ctx().registry
    t = reg.trees.get(tree_id)
    if t is None:
        raise common.ApiError(404, "unknown_tree", f"Unknown question tree {tree_id!r}.", f"Trees: {sorted(reg.trees)}.")
    dom = domain_for_tree(reg, t)
    p1, p2 = common.check_label(p1, "p1"), common.check_label(p2, "p2")
    if not p1 or not p2:                                # default: the last two complete periods (p1 = base, p2 = latest)
        done = common.complete_periods(dom or PREFERRED, ptype)
        if len(done) < 2:
            raise common.ApiError(400, "no_periods", "Fewer than two complete periods exist: pass p1 and p2.")
        p1, p2 = p1 or done[-2]["period"], p2 or done[-1]["period"]
    res = analysis.analyze_rca(t.root_metric, ptype, p1, p2, tree=t.id, domain=dom or PREFERRED)
    asked = {b.get("by"): b.get("question") for b in t.branches if isinstance(b, dict)}
    branches = [{**b, "question": asked.get(b["dimension"]), "top_drivers": b.get("top_drivers", [])[:5]} for b in res["branches"]]
    data = {"tree": _tree(reg, t), "domain": res["domain"], "metric": res["metric"], "period_type": res["period_type"],
            "p1": res["p1"], "p2": res["p2"], "total_change": res["total_change"], "branches": branches,
            "kpi_split": res.get("kpi_split"), "drilldown": res.get("drilldown"),
            "skipped_dimensions": res.get("skipped_dimensions", []), "stopped_because": res.get("stopped_because"),
            "metric_info": (res.get("metrics") or [{}])[0]}
    return common.envelope(data, res.get("caveats", []) + res.get("notes", []))
