"""GET /api/overview: KPI tiles (last complete ISO week vs the week before), 26-week sales series, open alerts."""
from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter
from fdp_mcp import tools

from .. import common
from .trends import load_annotations

router = APIRouter(tags=["overview"])

KPIS = ("sales", "units", "visits", "active_customers", "online_share")
WEEKS = 26
OPEN_ALERT_RULES = ("A5", "A9", "A10")        # A1 (data age) and A2 (dbt tests) are not business alerts
BR05_MARK = "BR05"


def _display(m: dict[str, Any], v: float | None) -> str | None:
    if v is None:
        return None
    if m.get("percent"):
        return f"{v * 100:.1f}%"
    return f"{v:,.0f}" if float(v).is_integer() or m["unit"] in ("units", "visits", "customers") else f"{v:,.1f}"


def tile(info: dict[str, Any], cur: float | None, prev: float | None, label: str, plabel: str, br05: str | None) -> dict[str, Any]:
    abs_chg = None if cur is None or prev is None else round(cur - prev, 8)
    pct = None if abs_chg is None or not prev else round(abs_chg / prev * 100, 2)
    t: dict[str, Any] = {
        "id": info["id"], "label": info["label"], "unit": info["unit"], "status": info["status"],
        "period": label, "previous_period": plabel, "value": cur, "previous": prev,
        "abs_change": abs_chg, "pct_change": pct,
        "direction": None if abs_chg is None else ("up" if abs_chg > 0 else "down" if abs_chg < 0 else "flat"),
        "display": _display(info, cur), "previous_display": _display(info, prev),
        "note": br05 if info["id"] == "online_share" else None}
    if info.get("percent") and abs_chg is not None:
        t["change_points"] = round(abs_chg * 100, 2)
        t["change_display"] = f"{abs_chg * 100:+.1f} pp"
    elif pct is not None:
        t["change_display"] = f"{pct:+.1f}%"
    return t


def annotations(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """events.yml entries overlapping the series, each with ``period``: the first week of the series it touches."""
    if not points:
        return []
    day = lambda v: dt.date.fromisoformat(str(v)[:10])
    out = load_annotations(day(points[0]["period_start"]), day(points[-1]["period_end"]))
    for a in out:
        a["period"] = next((p["period"] for p in points if day(p["period_end"]) >= day(a["start"])), None)
    return out


@router.get("/overview")
def overview():
    weeks = common.complete_periods("sales", "week")[-WEEKS:]
    if len(weeks) < 2:
        raise common.ApiError(503, "no_data", "Fewer than two complete weeks are available.", "Build the warehouse first.")
    labels = [w["period"] for w in weeks]
    res = tools.query_metrics(list(KPIS), "week", labels, None, domain="sales")
    rows = {r["period"]: r for r in res["data"]}
    cur_l, prev_l = labels[-1], labels[-2]
    info = {m["id"]: m for m in res["metrics"]}
    br05 = next((n for n in res["notes"] if BR05_MARK in n), None)
    tiles = [tile(info[k], rows[cur_l]["metrics"][k], rows[prev_l]["metrics"][k], cur_l, prev_l, br05) for k in KPIS]
    series = [{"period": r["period"], "period_start": r["period_start"], "period_end": r["period_end"],
               "value": r["metrics"]["sales"]} for r in res["data"]]
    alerts = tools.list_alerts()
    open_alerts = [a for a in alerts["alerts"] if a["rule"] in OPEN_ALERT_RULES]
    through, asof = res["data_through"], alerts.get("as_of_date") or common.as_of_date()
    partial = [p for p in tools.list_periods("sales", "week")["data"] if p["is_partial"]]
    statement = (f"Data as of {asof} (frozen clock: 'today' is always {asof}). KPIs compare the last complete ISO week "
                 f"{cur_l} ({weeks[-1]['period_start']} to {weeks[-1]['period_end']}) with {prev_l}."
                 + (f" The partial week {partial[-1]['period']} ({partial[-1]['period_start']} to "
                    f"{partial[-1]['period_end']}) is not shown." if partial else ""))
    data = {
        "kpis": tiles,
        "sales_series": {"metric": "sales", "unit": info["sales"]["unit"], "grain": "week", "points": series},
        "annotations": annotations(series),
        "open_alerts": {"count": len(open_alerts), "rules": list(OPEN_ALERT_RULES),
                        "by_rule": {r: sum(1 for a in open_alerts if a["rule"] == r) for r in OPEN_ALERT_RULES},
                        "top": [{"id": a["id"], "rule": a["rule"], "severity": a["severity"], "title": a["title"]}
                                for a in open_alerts[:5]]},
        "freshness": {"statement": statement, "data_through": through, "as_of_date": asof,
                      "last_complete_week": cur_l, "previous_week": prev_l,
                      "partial_week": partial[-1]["period"] if partial else None},
    }
    return common.envelope(data, res["notes"])
