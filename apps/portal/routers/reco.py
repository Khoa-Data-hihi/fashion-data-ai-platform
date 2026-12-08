"""Recommendations tab: model quality (query_metrics, reco domain), sample customers, one customer's list."""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter
from fdp_mcp import customers as cust
from fdp_mcp import tools

from .. import common

router = APIRouter(tags=["reco"])

METRICS = ("map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated")
BREAKDOWNS = ("age_band", "activity_level", "customer_type")
TOP_K = 12
SAMPLE = 12
MIN_VISITS = 3
MODELS = {                                    # documentation text, shown next to the table
    "popularity": "Most-sold articles of the last weeks, the same list for everyone (the baseline every lift is measured against).",
    "age_band_popularity": "Most-sold articles inside the customer's age band.",
    "repurchase": "The customer's own earlier articles, recency-weighted.",
    "bought_together": "Articles often bought by the same customers within 14 days of the customer's recent articles.",
    "blend": "Rank-fusion of the baselines above; this is the list the portal serves.",
}
CAVEAT = ("Synthetic sample data and simple baseline recommenders (popularity, age-band popularity, repurchase, "
          "bought-together and their blend), not a trained ranking model. MAP@12 is measured offline on one short hold-out "
          "window with a few hundred customers, so differences between models are small and noisy; it says nothing about "
          "online results or revenue. Do not compare these numbers with the Kaggle leaderboard.")
# Customers with a served list and at least MIN_VISITS visits, in a fixed (md5) order: deterministic, not random.
SAMPLE_SQL = (
    "WITH served AS (SELECT DISTINCT customer_id FROM reco.reco_predictions WHERE model = 'blend'), "
    "picked AS (SELECT s.customer_id, c.age_band, md5(s.customer_id) AS h FROM served s "
    "JOIN gold.dim_customer c ON c.customer_id = s.customer_id), "
    "visits AS (SELECT customer_id, count(*) AS visits FROM gold.fact_visit GROUP BY customer_id) "
    "SELECT p.customer_id, p.age_band, v.visits FROM picked p JOIN visits v ON v.customer_id = p.customer_id "
    "WHERE v.visits >= ? ORDER BY p.h LIMIT ?")


def _model_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in res["data"]:
        out.append({"model": (r.get("keys") or {}).get("model"), "segment": r["value"], "metrics": r["metrics"]})
    order = list(MODELS)
    return sorted(out, key=lambda x: (x["segment"] != "(All)", str(x["segment"]),
                                      order.index(x["model"]) if x["model"] in order else len(order)))


@router.get("/reco/overview")
def reco_overview():
    periods = tools.list_periods("reco", "validation_window")["data"]
    if not periods:
        raise common.ApiError(503, "no_data", "No recommendation evaluation run exists.",
                              "Run `uv run python -m reco.baselines` and rebuild the reco mart.")
    latest = periods[-1]
    labels = [latest["period"]]
    total = tools.query_metrics(list(METRICS), "validation_window", labels, None, domain="reco")
    breakdowns, notes = [], list(total["notes"])
    for dim in BREAKDOWNS:
        r = tools.query_metrics(list(METRICS), "validation_window", labels, dim, domain="reco")
        breakdowns.append({"id": dim, "rows": _model_rows(r)})
    m = re.search(r"cutoff (\d{4}-\d{2}-\d{2})", latest["period"])
    alerts = tools.list_alerts()
    a10 = alerts["rules"].get("A10", {})
    a10_alerts = [a for a in alerts["alerts"] if a["rule"] == "A10"]
    data = {
        "metrics": total["metrics"],
        "evaluation": {"label": latest["period"], "window_start": latest["period_start"], "window_end": latest["period_end"],
                       "cutoff_date": m.group(1) if m else None, "runs_available": len(periods)},
        "models": [{"model": row["model"], "description": MODELS.get(row["model"], ""), "metrics": row["metrics"]}
                   for row in _model_rows(total)],
        "breakdowns": breakdowns,
        "a10": {"status": a10.get("status"), "fired": bool(a10.get("fired")), "blend_map_at_12": a10.get("blend_map_at_12"),
                "popularity_map_at_12": a10.get("popularity_map_at_12"),
                "segments_below_popularity": a10.get("segments_below_popularity"), "evidence": a10.get("evidence", []),
                "alerts": [{"id": a["id"], "severity": a["severity"], "title": a["title"]} for a in a10_alerts]},
        "caveat": CAVEAT,
    }
    return common.envelope(data, [CAVEAT, *notes])


@router.get("/reco/customers")
def reco_customers():
    res = common.ctx().db.query(SAMPLE_SQL, [MIN_VISITS, SAMPLE], max_rows=SAMPLE)
    rows = [{"customer": common.short_id(r[0]), "age_band": r[1], "visits": int(r[2])} for r in res.rows]
    notes = [(f"{SAMPLE} example customers with at least {MIN_VISITS} visits, always the same ones. Customers are shown by "
              "the first 8 characters of their id.")]
    return common.envelope({"customers": rows}, notes)


@router.get("/reco/customer/{prefix}")
def reco_customer(prefix: str):
    cid = common.resolve_customer(prefix)
    prof = cust.get_customer_profile(cid)
    rec = cust.recommend_for_customer(cid, TOP_K)
    p = prof["purchases"]
    data = {
        "customer": common.short_id(cid),
        "attributes": prof["attributes"],
        "purchases": p,
        "preferred_channel": prof["preferred_channel"],
        "channels": prof["channels"],
        "flags": prof["flags"],
        "top": {k: prof[k] for k in ("top_product_groups", "top_index_groups", "top_colour_groups") if k in prof},
        "recommendations": {"model": rec["model"], "run_id": rec["run_id"], "k": rec["k"], "items": [
            {"rank": r["rank"], "article_id": str(r["article_id"]), "product_name": r.get("product_name"),
             "product_type": r.get("product_type"), "product_group": r.get("product_group"),
             "index_group": r.get("index_group"), "colour_group": r.get("colour_group"), "department": r.get("department"),
             "reason": r["reason"], "reason_detail": r.get("reason_detail"), "score": r["score"]} for r in rec["data"]]},
    }
    return common.envelope(data, common.notes_of(prof) + common.notes_of(rec))
