"""GET /api/trends: a metric over time via get_trend (refusals come back as 400 with the tool's message)."""
from __future__ import annotations

import datetime as dt
from typing import Any

import yaml
from fastapi import APIRouter, Query
from fdp_mcp import analysis

from .. import common

router = APIRouter(tags=["trends"])
ANNOTATION_LABEL = "annotation, not from the data"


def load_annotations(start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    """User-provided events from apps/portal/events.yml (empty by default), clipped to the requested range."""
    path = common.portal_settings().events_file
    if not path.is_file():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    items = raw.get("events") if isinstance(raw, dict) else None
    out = []
    for e in items or []:
        if not isinstance(e, dict) or not e.get("label"):
            continue
        try:
            s = dt.date.fromisoformat(str(e.get("start") or e.get("date")))
            t = dt.date.fromisoformat(str(e.get("end") or e.get("start") or e.get("date")))
        except ValueError:
            continue
        if t >= start and s <= end:
            out.append({"start": s.isoformat(), "end": t.isoformat(), "label": str(e["label"]),
                        "note": str(e.get("note") or ""), "kind": ANNOTATION_LABEL})
    return out


@router.get("/trends")
def trends(metric: str = Query(...), grain: str = Query("week"), start: str = Query(...), end: str = Query(...),
           domain: str = Query("sales"), dim: str | None = Query(None)):
    metric = common.check_ident(metric, "metric", required=True)
    domain = common.check_ident(domain, "domain", required=True)
    dim = common.check_ident(dim, "dim")
    grain = common.check_ident(grain, "grain", required=True).lower()
    d0, d1 = common.check_date(start, "start"), common.check_date(end, "end")
    res = analysis.get_trend(metric, grain, d0.isoformat(), d1.isoformat(), dim, domain)
    data = {k: res[k] for k in ("domain", "metric", "grain", "range", "dimension", "source", "series", "summary") if k in res}
    data["metric_info"] = (res.get("metrics") or [{}])[0]
    data["annotations"] = load_annotations(d0, d1)
    return common.envelope(data, res.get("notes", []))
