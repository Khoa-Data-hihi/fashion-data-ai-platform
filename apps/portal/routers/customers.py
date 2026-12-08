"""Customer tab: segments (query_metrics breakdowns) and the cohort retention matrix (fixed SQL on the cohort mart)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fdp_mcp import tools

from .. import common

router = APIRouter(tags=["customers"])

DIMENSIONS = ("age_band", "club_member_status", "fashion_news_frequency", "preferred_channel")
SEGMENT_METRICS = ("active_customers", "repeat_rate", "new_share", "omnichannel_share")
# fixed statement: identifiers are literals, there is no parameter at all
COHORT_SQL = ("SELECT cohort_month, months_since_first, cohort_size, active_customers, is_partial "
              "FROM gold.mart_customer_cohort ORDER BY cohort_month, months_since_first")


def _seg_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"value": r["value"], **r["metrics"], "display": r.get("display", {})} for r in res["data"]]


@router.get("/customers/segments")
def segments():
    month = common.complete_periods("customer", "month")
    if not month:
        raise common.ApiError(503, "no_data", "No complete month in the customer mart.", "Build the warehouse first.")
    mlabel = month[-1]["period"]
    notes: list[str] = []
    dims, info = [], []
    total: dict[str, Any] = {}
    for key, ptype, periods in (("ltd", "ltd", None), ("month", "month", [mlabel])):
        r = tools.query_metrics(list(SEGMENT_METRICS), ptype, periods, None, domain="customer")
        total[key] = _seg_rows(r)[0] if r["data"] else None
        notes += r["notes"]
        info = info or r["metrics"]
    for dim in DIMENSIONS:
        entry: dict[str, Any] = {"id": dim}
        for key, ptype, periods in (("ltd", "ltd", None), ("month", "month", [mlabel])):
            r = tools.query_metrics(list(SEGMENT_METRICS), ptype, periods, dim, domain="customer")
            entry[key] = _seg_rows(r)
            notes += r["notes"]
        dims.append(entry)
    notes.append("Segment rows overlap and are distinct counts, so never add them up; the total is shown separately.")
    notes.append("Sales per customer segment are not shown on this page: the customer figures include no certified sales figure.")
    data = {"periods": {"ltd": "LTD", "month": mlabel}, "metrics": info, "total": total, "dimensions": dims}
    return common.envelope(data, notes)


def build_cohort(rows: list[tuple]) -> dict[str, Any]:
    """Pure: rows (cohort_month, months_since_first, cohort_size, active_customers, is_partial) -> retention matrix."""
    cohorts: dict[str, dict[str, Any]] = {}
    max_m = 0
    for cm, k, size, active, partial in rows:
        key = str(cm)[:7]
        c = cohorts.setdefault(key, {"cohort_month": key, "cohort_size": int(size), "is_partial": False, "cells": []})
        retention = round(int(active) / int(size), 6) if size else None
        c["cells"].append({"months_since_first": int(k), "active_customers": int(active), "retention": retention,
                           "is_partial": bool(partial)})
        if int(k) == 0:
            c["is_partial"] = bool(partial)               # the cohort month itself is still running
        max_m = max(max_m, int(k))
    return {"retention_definition": "retention = active_customers in month k / cohort_size (customers whose first purchase "
                                    "was in the cohort month)",
            "months": list(range(max_m + 1)), "cohorts": list(cohorts.values())}


@router.get("/customers/cohort")
def cohort():
    res = common.ctx().db.query(COHORT_SQL, max_rows=2000)
    data = build_cohort(res.rows)
    notes = [("Months that are not finished at the as-of date are marked partial: a low value there is not a drop in "
              "retention."),
             "Cohorts are small in the sample (a few dozen to ~130 customers): treat single cells as noisy."]
    if res.truncated:
        notes.append("Only the first 2000 cohort cells are shown.")
    return common.envelope(data, notes)
