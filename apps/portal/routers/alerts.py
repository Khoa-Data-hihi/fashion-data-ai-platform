"""GET /api/alerts: rule-based alerts as of the frozen clock (or a replay date) via list_alerts."""
from __future__ import annotations

from fastapi import APIRouter, Query
from fdp_mcp import tools

from .. import alert_text, common

router = APIRouter(tags=["alerts"])


@router.get("/alerts")
def alerts(as_of: str | None = Query(None), lookback_weeks: int = Query(8, ge=1, le=52)):
    if as_of:
        d = common.check_date(as_of, "as_of")
        through = common.data_through()
        start = (tools.list_periods("sales", "ltd")["data"] or [{}])[0].get("period_start")
        if through and d.isoformat() > through:
            raise common.ApiError(400, "invalid_input", f"as_of {d} is after the end of the data ({through}).",
                                  "Use a date up to the data end, or omit it for the frozen as-of date.")
        if start and d.isoformat() < start:
            raise common.ApiError(400, "invalid_input", f"as_of {d} is before the start of the data ({start}).")
        as_of = d.isoformat()
    res = tools.list_alerts(as_of, lookback_weeks)
    data = {k: res[k] for k in ("as_of_date", "data_as_of_date", "clock", "lookback_weeks", "alerts", "rules") if k in res}
    data["alerts"] = alert_text.for_people(data.get("alerts", []))
    return common.envelope(data, [res.get("clock", "")])
