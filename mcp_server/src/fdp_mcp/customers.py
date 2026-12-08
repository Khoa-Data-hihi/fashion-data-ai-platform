"""Customer-level tools: `recommend_for_customer` and `get_customer_profile`.

Both answer for ONE customer id given by the caller and return only that customer's data (ranked recommendations,
or aggregates of the purchase history: no raw lines). The id is validated (non-empty, letters and digits, at most 64
characters) and travels only as a bound parameter; every table and column name below is a code constant, never client
input. Thresholds (active / lapsed windows, preferred-channel band, the as-of date) come from the dbt vars through the
registry helper `load_dbt_vars`, never from literals. A data scope (FDP_SCOPE) refuses both tools: it cannot be applied
to a single customer.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from . import scope as scope_mod
from .db import DatabaseError
from .registry import load_dbt_vars
from .sql_builders import QueryError, jsonable
from .tools import Context, FdpError, _guard, get_context

CUSTOMER_ID_RE = re.compile(r"^[A-Za-z0-9]{1,64}$")
MAX_K = 12                          # the competition asks for 12 articles; reco.reco_predictions holds the top 12
SERVING_KIND = "serving"
SERVED_MODEL = "blend"
TOP_N = 3

PREDICTIONS, RUNS = "reco.reco_predictions", "reco.reco_runs"
DIM_ARTICLE, DIM_CUSTOMER, FACT_VISIT, FACT_LINE = "gold.dim_article", "gold.dim_customer", "gold.fact_visit", "gold.fact_sales_line"
# output name -> dim_article column (no images, no free text description)
ARTICLE_ATTRS = (("product_name", "prod_name"), ("product_type", "product_type_name"),
                 ("product_group", "product_group_name"), ("index_group", "index_group_name"),
                 ("colour_group", "colour_group_name"), ("department", "department_name"))
# profile "top 3" dimensions: output name -> dim_article column
TOP_DIMS = (("product_groups", "product_group_name"), ("index_groups", "index_group_name"),
            ("colour_groups", "colour_group_name"))
REASON_TEXT = {
    "repurchase": "the customer's own earlier articles, recency-weighted",
    "bought_together": "often bought by the same customers within 14 days of the customer's recent articles",
    "age_band_popularity": "popular in the last 7 days among customers of the same age band",
    "popularity": "among the most sold articles of the last 7 days (same list for everyone)",
}
CHANNEL_CAVEAT_RULE = "BR05"
BASELINE_NOTE = "baseline recommender (popularity / repurchase / bought-together blend)"


# ------------------------------------------------------------------------------------------ pure validation
def validate_customer_id(value: Any) -> str:
    """Non-empty string of letters and digits, at most 64 characters (the source id is a 64-character hash)."""
    if not isinstance(value, str) or not value.strip():
        raise QueryError("customer_id must be a non-empty string (the full 64-character customer hash).")
    cid = value.strip()
    if len(cid) > 64 or not CUSTOMER_ID_RE.match(cid):
        raise QueryError("customer_id must contain only letters and digits and be at most 64 characters long "
                         f"(got {len(cid)} characters). Use the full customer hash as it appears in the data.")
    return cid


def short_id(cid: str) -> str:
    return cid[:8] + "..."


def validate_k(k: Any, max_rows: int) -> int:
    """k in 1..12 (bool and non-integers refused); the row cap FDP_MAX_ROWS may lower it further."""
    if isinstance(k, bool) or not isinstance(k, int):
        raise QueryError(f"k must be an integer between 1 and {MAX_K}, got {k!r}.")
    if not 1 <= k <= MAX_K:
        raise QueryError(f"k must be between 1 and {MAX_K} (the recommendation lists hold 12 items), got {k}.")
    return min(k, max(1, int(max_rows)))


def unknown_customer_message(cid: str, what: str) -> str:
    return (f"Customer {short_id(cid)} was not found in the warehouse ({what}). Check: (1) the id is the FULL 64-character "
            "hash, not a shortened id shown in a portal; (2) it is copied exactly (lower-case, no spaces or quotes); "
            "(3) it belongs to the dataset this server serves (the sample warehouse holds a small subset of customers, "
            "see get_data_status). No customer was guessed and no list was substituted.")


# ------------------------------------------------------------------------------------------ pure SQL builders
def build_latest_serving_run_query() -> tuple[str, list[Any]]:
    return ((f"SELECT run_id, as_of_date, cutoff_date, created_at FROM {RUNS} WHERE kind = ? "
            "ORDER BY as_of_date DESC, created_at DESC LIMIT 1"), [SERVING_KIND])


def build_recommendation_query(customer_id: str, as_of: dt.date, k: int, model: str = SERVED_MODEL) -> tuple[str, list[Any]]:
    cols = ", ".join(f"a.{col} AS {out}" for out, col in ARTICLE_ATTRS)
    sql = (f"SELECT p.rank, p.article_id, p.score, p.reason, {cols}\n"
           f"FROM {PREDICTIONS} AS p LEFT JOIN {DIM_ARTICLE} AS a ON a.article_id = p.article_id\n"
           "WHERE p.customer_id = ? AND p.model = ? AND p.as_of_date = ?\nORDER BY p.rank\nLIMIT ?")
    return sql, [customer_id, model, as_of, int(k)]


def build_customer_row_query(customer_id: str) -> tuple[str, list[Any]]:
    return ((f"SELECT first_purchase_date, last_purchase_date, purchase_line_count, age_band, club_member_status, "
            f"fashion_news_frequency, is_new_customer_reportable FROM {DIM_CUSTOMER} WHERE customer_id = ?"), [customer_id])


def build_channel_query(customer_id: str) -> tuple[str, list[Any]]:
    """One row per channel: visits (BR04: customer x day x channel), lines, sales (price index)."""
    return ((f"SELECT sales_channel, COUNT(*) AS visits, SUM(lines) AS lines, SUM(sales) AS sales FROM {FACT_VISIT} "
            "WHERE customer_id = ? GROUP BY sales_channel ORDER BY sales_channel"), [customer_id])


def build_top_query(customer_id: str, article_column: str, n: int = TOP_N) -> tuple[str, list[Any]]:
    """Top n values of one article attribute by sales (price index), with line counts. `article_column` must be one of
    the code constants in TOP_DIMS (checked), never client input."""
    if article_column not in {c for _, c in TOP_DIMS}:
        raise QueryError(f"Unsupported article attribute {article_column!r}.")
    sql = (f"SELECT COALESCE(a.{article_column}, '(unknown)') AS value, SUM(f.price) AS sales, COUNT(*) AS lines\n"
           f"FROM {FACT_LINE} AS f LEFT JOIN {DIM_ARTICLE} AS a ON a.article_id = f.article_id\n"
           "WHERE f.customer_id = ?\nGROUP BY 1\nORDER BY sales DESC, value\nLIMIT ?")
    return sql, [customer_id, int(n)]


def build_totals_query(customer_id: str) -> tuple[str, list[Any]]:
    return f"SELECT SUM(price), COUNT(*) FROM {FACT_LINE} WHERE customer_id = ?", [customer_id]


# ------------------------------------------------------------------------------------------ pure logic
def preferred_channel(store_visits: int, online_visits: int, both_min: float, both_max: float) -> str:
    """Same rule as the customer mart: store-visit share in [both_min, both_max] -> 'both', above -> 'store', below -> 'online'."""
    total = store_visits + online_visits
    if total == 0:
        return "(unknown)"
    share = store_visits / total
    if share > both_max:
        return "store"
    if share < both_min:
        return "online"
    return "both"


def activity_flags(last_purchase: dt.date | None, as_of: dt.date, active_days: int, lapsed_days: int) -> dict[str, Any]:
    """BR02 / BR09, windows (as_of - N, as_of] as in the customer mart: active = last purchase within the last
    `active_days` days; lapsed = had purchases but none in the last `lapsed_days` days. No purchase: neither."""
    if last_purchase is None:
        return {"days_since_last_purchase": None, "is_active": False, "is_lapsed": False}
    days = (as_of - last_purchase).days
    return {"days_since_last_purchase": days, "is_active": last_purchase > as_of - dt.timedelta(days=active_days),
            "is_lapsed": last_purchase <= as_of - dt.timedelta(days=lapsed_days)}


def shape_recommendations(rows: list[tuple], columns: list[str]) -> list[dict[str, Any]]:
    out = []
    for raw in rows:
        r = dict(zip(columns, raw, strict=True))
        item = {"rank": int(r["rank"]), "article_id": r["article_id"], "score": round(float(r["score"]), 6),
                "reason": r["reason"], "reason_detail": REASON_TEXT.get(r["reason"], r["reason"])}
        item.update({out_name: r[out_name] for out_name, _ in ARTICLE_ATTRS})
        out.append(item)
    return out


def shape_top(rows: list[tuple], total_sales: float | None) -> list[dict[str, Any]]:
    out = []
    for value, sales, lines in rows:
        share = (float(sales) / float(total_sales)) if total_sales else None
        out.append({"value": value, "sales": round(float(sales), 4), "sales_share": None if share is None else round(share, 4),
                    "lines": int(lines)})
    return out


# ------------------------------------------------------------------------------------------ context helpers
def _refuse_scope() -> None:
    if scope_mod.current_scope():
        raise scope_mod.ScopeError("Access denied: customer-level tools return one customer's data, which a data scope "
                                   "(FDP_SCOPE) cannot be applied to. Use query_metrics with the scope's breakdown.")


def _data_through(ctx: Context, fallback: Any = None) -> Any:
    """Transaction data date (sales domain), else the fallback."""
    sales = ctx.registry.specs.get("sales")
    if sales is not None:
        try:
            return ctx.data_through(sales) or fallback
        except DatabaseError:
            return fallback
    return fallback


def _channel_caveat(ctx: Context) -> list[str]:
    rule = ctx.registry.rules.get(CHANNEL_CAVEAT_RULE)
    if rule is None or rule.confirmed is not False:
        return []
    return [(f"CAVEAT {rule.id} ({rule.name}) is ASSUMED, not confirmed: {rule.rule} "
            f"To confirm: {rule.confirm_with or 'n/a'}. State this caveat in the answer.")]


def _thresholds(ctx: Context) -> dict[str, Any]:
    path = ctx.settings.dbt_project_path
    if not path.is_file():
        raise FdpError(f"dbt_project.yml not found at {path}: the activity thresholds (BR02, BR09, BR11) are read from its vars.")
    v = load_dbt_vars(path)
    need = ("as_of_date", "active_window_days", "lapsed_window_days", "preferred_channel_both_min", "preferred_channel_both_max")
    missing = [n for n in need if n not in v]
    if missing:
        raise FdpError(f"dbt vars {missing} are missing in dbt_project.yml; cannot compute the customer flags.")
    as_of = v["as_of_date"]
    return {"as_of_date": as_of if isinstance(as_of, dt.date) else dt.date.fromisoformat(str(as_of)),
            "active_window_days": int(v["active_window_days"]), "lapsed_window_days": int(v["lapsed_window_days"]),
            "both_min": float(v["preferred_channel_both_min"]), "both_max": float(v["preferred_channel_both_max"])}


# ------------------------------------------------------------------------------------------ recommend_for_customer
@_guard
def recommend_for_customer(customer_id: str, k: int = MAX_K, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    _refuse_scope()
    cid = validate_customer_id(customer_id)
    n = validate_k(k, ctx.settings.max_rows)
    sql, params = build_latest_serving_run_query()
    try:
        run = ctx.db.query(sql, params, max_rows=1).rows
    except DatabaseError as exc:
        raise FdpError("Recommendations are not available: the reco tables could not be read "
                       f"({exc}). Run `uv run python -m reco.baselines` to build reco.reco_predictions.") from exc
    if not run:
        raise FdpError(f"No serving run found in {RUNS}: run `uv run python -m reco.baselines` first.")
    run_id, as_of, _cutoff, _created = run[0]
    sql, params = build_recommendation_query(cid, as_of, n)
    res = ctx.db.query(sql, params)
    data = shape_recommendations(res.rows, res.columns)
    notes = [(f"{BASELINE_NOTE}: the list is the 'blend' model of serving run {run_id} (trained on data up to {as_of}); "
             "`reason` is the baseline that contributed most to the item."),
             "`score` is a fused rank score, comparable only inside this customer's list.",
             ("Offline quality (MAP@12) per model and segment: query_metrics(['map_at_12'], 'validation_window', "
             "breakdown=..., domain='reco').")]
    if not data:
        sql, params = build_customer_row_query(cid)
        if not ctx.db.query(sql, params, max_rows=1).rows:
            raise FdpError(unknown_customer_message(cid, f"{DIM_CUSTOMER}"))
        notes.append(f"Customer {short_id(cid)} exists but has no recommendations in serving run {run_id}: the engine "
                     "serves customers who purchased at least once. No list was substituted.")
    elif all(d["reason"] in ("popularity", "age_band_popularity") for d in data):
        notes.append("Every item comes from a popularity list: the customer has no usable purchase history (cold start), so "
                     "the items are not personalised beyond the age band.")
    if res.truncated or n < k:
        notes.append(f"List cut at {n} items (FDP_MAX_ROWS={ctx.settings.max_rows}).")
    return {"customer_id": cid, "model": SERVED_MODEL, "run_id": run_id, "as_of_date": jsonable(as_of),
            "data_through": jsonable(_data_through(ctx, as_of)), "k": n, "row_count": len(data),
            "truncated": bool(res.truncated or n < k), "data": data, "notes": notes}


# ------------------------------------------------------------------------------------------ get_customer_profile
@_guard
def get_customer_profile(customer_id: str, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    _refuse_scope()
    cid = validate_customer_id(customer_id)
    th = _thresholds(ctx)
    sql, params = build_customer_row_query(cid)
    rows = ctx.db.query(sql, params, max_rows=1).rows
    if not rows:
        raise FdpError(unknown_customer_message(cid, f"{DIM_CUSTOMER}"))
    first, last, lines_total, age_band, club, news, reportable = rows[0]

    sql, params = build_channel_query(cid)
    ch = ctx.db.query(sql, params).rows
    visits = sum(int(r[1]) for r in ch)
    store = sum(int(r[1]) for r in ch if r[0] == "Store")
    online = sum(int(r[1]) for r in ch if r[0] == "Online")
    channels = [{"sales_channel": r[0], "visits": int(r[1]), "lines": int(r[2]), "sales": round(float(r[3]), 4),
                 "visit_share": round(int(r[1]) / visits, 4) if visits else None} for r in ch]
    sql, params = build_totals_query(cid)
    total_sales, total_lines = ctx.db.query(sql, params, max_rows=1).rows[0]
    top: dict[str, list[dict[str, Any]]] = {}
    for out_name, col in TOP_DIMS:
        sql, params = build_top_query(cid, col)
        top[f"top_{out_name}"] = shape_top(ctx.db.query(sql, params, max_rows=TOP_N).rows, total_sales)
    flags = activity_flags(last, th["as_of_date"], th["active_window_days"], th["lapsed_window_days"])

    notes = ["Aggregates only (no purchase lines). Money values are a price index (BR01), not currency; sales are gross.",
             "Visit = one customer on one day in one channel (BR04); visits add up across channels."]
    if lines_total == 0 or first is None:
        notes.append(f"Customer {short_id(cid)} exists but has no purchases: counts are 0 and the flags are false.")
    notes += [("is_new_customer_reportable (BR03): the first purchase is on or after the reporting start date; earlier first "
              "purchases are not reported as new because the data starts on 2018-09-20."),
              (f"Windows are read from the dbt vars: active = a purchase in the last {th['active_window_days']} days (BR02), "
              f"lapsed = no purchase in the last {th['lapsed_window_days']} days (BR09); as of {th['as_of_date']}.")]
    if channels:
        notes += _channel_caveat(ctx)
    return {"customer_id": cid, "as_of_date": jsonable(th["as_of_date"]), "data_through": jsonable(_data_through(ctx)),
            "attributes": {"age_band": age_band, "club_member_status": club, "fashion_news_frequency": news},
            "purchases": {"first_purchase_date": jsonable(first), "last_purchase_date": jsonable(last),
                          "days_since_last_purchase": flags["days_since_last_purchase"], "visits": visits,
                          "lines": int(total_lines or 0), "sales": round(float(total_sales or 0.0), 4),
                          "sales_unit": "price index"},
            "channels": channels,
            "preferred_channel": preferred_channel(store, online, th["both_min"], th["both_max"]),
            **top,
            "flags": {"is_new_customer_reportable": bool(reportable),
                      "is_active": flags["is_active"], "active_window_days": th["active_window_days"],
                      "is_lapsed": flags["is_lapsed"], "lapsed_window_days": th["lapsed_window_days"]},
            "row_count": 1, "truncated": False, "notes": notes}
