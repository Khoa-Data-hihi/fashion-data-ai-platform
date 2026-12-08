"""GET /api/metrics: the certified-metric catalog per domain with the dimensions each can be trended by."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fdp_mcp import tools
from fdp_mcp.sql_builders import QueryError, daily_parts

from .. import common

router = APIRouter(tags=["catalog"])
GRAINS = ("day", "week", "month")


def trend_options(spec, m) -> tuple[list[str], list[dict[str, Any]]]:
    """Grains and dimensions get_trend accepts for metric m (daily mart when it can be built, else the period mart)."""
    if not spec.has_daily:
        return [], []
    try:
        daily_parts(spec, m)
        daily_ok = True
    except QueryError:
        daily_ok = False
    grains = list(GRAINS) if daily_ok else (["week", "month"] if m.in_period_mart else [])
    dims = []
    for d in spec.dimensions.values():
        if daily_ok and d.in_daily_mart:
            g = list(GRAINS)
        elif m.in_period_mart:
            g = ["week", "month"]
        else:
            continue
        dims.append({"id": d.id, "label": d.label, "grains": g})
    return grains, dims


@router.get("/metrics")
def metrics():
    c = common.ctx()
    domains, draft = [], 0
    for dom, spec in c.registry.specs.items():
        listing = tools.list_metrics(dom)
        items = []
        for m in listing["metrics"]:
            if m["status"] != "certified":
                draft += 1
                continue
            grains, dims = trend_options(spec, spec.metrics[m["id"]])
            items.append({"id": m["id"], "label": m["label"], "unit": m["unit"], "additivity": m["additivity"],
                          "status": m["status"], "percent": bool(m.get("percent")), "description": m["description"],
                          "trend": {"available": bool(grains), "grains": grains, "dimensions": dims}})
        domains.append({"domain": dom, "has_daily_grain": spec.has_daily, "period_types": listing["period_types"],
                        "metrics": items,
                        "dimensions": [{"id": d["id"], "label": d["label"], "values": d["values"]} for d in listing["dimensions"]]})
    notes = ["Only certified metrics are listed; draft metrics are not shown."]
    return common.envelope({"domains": domains, "not_listed_draft": draft}, notes)
