"""Products tab: concentration, lifecycle, top articles (fixed SQL), search and similar articles (RAG tools)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from fdp_mcp import search, tools

from rag import retriever as rr

from .. import common

router = APIRouter(tags=["products"])
MAX_TOP = 25
MAX_LIFECYCLE_WEEKS = 52
SNIPPET_MAX = 200
PERIOD_TYPES = ("week", "month", "ltd")
SEARCH_FILTERS = ("index_group", "product_group", "product_type", "colour_group")

# Lifecycle: complete weeks only (is_partial rows would understate), pooled ratio sales / articles_active.
LIFECYCLE_SQL = (
    "SELECT weeks_since_launch, index_group, sum(sales) AS sales, sum(articles_active) AS articles_active, "
    "sum(units) AS units, count(DISTINCT first_sale_week) AS launch_weeks "
    "FROM gold.mart_product_lifecycle WHERE NOT is_partial AND weeks_since_launch <= ? "
    "GROUP BY weeks_since_launch, index_group HAVING sum(articles_active) > 0 ORDER BY index_group, weeks_since_launch")
# Top articles: article is a catalogue entity; ids are text; price is a price index; every row is one unit.
TOP_SQL = (
    "SELECT f.article_id, a.prod_name, a.index_group_name, a.product_type_name, a.colour_group_name, "
    "sum(f.price) AS sales, count(*) AS units, "
    "sum(f.price) / sum(sum(f.price)) OVER () AS sales_share "
    "FROM gold.fact_sales_line f JOIN gold.dim_article a ON a.article_id = f.article_id "
    "WHERE f.date_day BETWEEN ? AND ? "
    "GROUP BY f.article_id, a.prod_name, a.index_group_name, a.product_type_name, a.colour_group_name "
    "ORDER BY sales DESC, f.article_id LIMIT ?")


def _snippet(text: str | None) -> str | None:
    """Catalogue ``detail_desc`` on one line, at most SNIPPET_MAX characters; None when the article has none."""
    flat = " ".join((text or "").split())
    if not flat:
        return None
    return flat if len(flat) <= SNIPPET_MAX else flat[:SNIPPET_MAX - 1].rstrip() + "\u2026"


def _with_descriptions(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Search hits without score internals, each with a ``description`` snippet (ids bound, one query)."""
    ids = [str(r["article_id"]) for r in results]
    found: dict[str, str | None] = {}
    if ids:
        sql = f"SELECT article_id, detail_desc FROM gold.dim_article WHERE article_id IN ({', '.join('?' * len(ids))})"
        found = {str(r[0]): r[1] for r in common.ctx().db.query(sql, ids, max_rows=len(ids)).rows}
    return [{**{k: v for k, v in r.items() if k != "score_parts"}, "description": _snippet(found.get(str(r["article_id"])))}
            for r in results]


@router.get("/products/concentration")
def concentration():
    months = tools.list_periods("product", "month")["data"]
    labels = [m["period"] for m in months]
    res = tools.query_metrics(["top1pct_concentration", "articles_sold"], "month", labels, None, domain="product")
    series = [{"period": r["period"], "period_start": r["period_start"], "period_end": r["period_end"],
               "is_partial": r["is_partial"], "top1pct_concentration": r["metrics"]["top1pct_concentration"],
               "articles_sold": r["metrics"]["articles_sold"],
               "display": r.get("display", {}).get("top1pct_concentration")} for r in res["data"]]
    return common.envelope({"metrics": res["metrics"], "series": series}, res["notes"])


@router.get("/products/lifecycle")
def lifecycle(max_weeks: int = Query(26, ge=1, le=MAX_LIFECYCLE_WEEKS)):
    res = common.ctx().db.query(LIFECYCLE_SQL, [max_weeks], max_rows=2000)
    groups: dict[str, list[dict[str, Any]]] = {}
    for k, grp, sales, active, units, launches in res.rows:
        groups.setdefault(grp, []).append({"weeks_since_launch": int(k), "sales_per_active_article": round(sales / active, 6),
                                           "articles_active": int(active), "launch_cohorts": int(launches)})
    data = {"definition": "sales per active article = sum(sales) / sum(articles_active) over all launch weeks, by weeks "
                          "since the launch week (0 = launch week)", "unit": "price index per active article",
            "max_weeks": max_weeks, "index_groups": [{"index_group": g, "points": p} for g, p in sorted(groups.items())]}
    notes = ["Sales are a price index, not currency.",
             "Only complete weeks are used; launch-censored articles (BR08) are excluded by the mart.",
             "Late weeks pool fewer launch cohorts: read the right end of a curve with care."]
    return common.envelope(data, notes)


@router.get("/products/top")
def top(period_type: str | None = Query(None), period: str | None = Query(None), limit: int = Query(10, ge=1, le=MAX_TOP)):
    label = common.check_label(period, "period")
    # Without period_type: a week label (2020-W38) means week; otherwise month.
    ptype = (period_type or ("week" if label and "-W" in label.upper() else "month")).lower()
    if ptype not in PERIOD_TYPES:
        raise common.ApiError(400, "invalid_input", f"period_type must be one of {list(PERIOD_TYPES)}.")
    rows = tools.list_periods("sales", ptype)["data"]
    if label is None:
        done = [p for p in rows if not p["is_partial"]]
        chosen = (done or rows)[-1] if rows else None
    else:
        chosen = next((p for p in rows if p["period"].lower() == label.lower()), None)
        if chosen is None:
            raise common.ApiError(400, "unknown_period", f"No {ptype} period {label!r}.",
                                  f"Valid examples: {[p['period'] for p in rows[-3:]]}.")
    if chosen is None:
        raise common.ApiError(503, "no_data", f"No {ptype} periods exist.", "Build the warehouse first.")
    res = common.ctx().db.query(TOP_SQL, [chosen["period_start"], chosen["period_end"], limit], max_rows=MAX_TOP)
    articles = [{"rank": i + 1, "article_id": str(r[0]), "product_name": r[1], "index_group": r[2], "product_type": r[3],
                 "colour_group": r[4], "sales": round(r[5], 6), "units": int(r[6]), "sales_share": round(r[7], 6)}
                for i, r in enumerate(res.rows)]
    data = {"period_type": ptype, "period": chosen["period"], "period_start": chosen["period_start"],
            "period_end": chosen["period_end"], "is_partial": chosen["is_partial"], "unit": "price index", "limit": limit,
            "articles": articles,
            "periods": [{k: p[k] for k in ("period", "period_start", "period_end", "is_partial")} for p in rows]}
    notes = ["Sales are a price index, not currency; units are transaction rows (never de-duplicated).",
             "Sales share is an article's share of all sales in the period.",
             "This ranking uses the certified sales and units figures; it is not a metric of its own."]
    if chosen["is_partial"]:
        notes.append(f"{chosen['period']} is a partial period (BR06): do not compare it with complete periods.")
    return common.envelope(data, notes)


def _filter_options() -> dict[str, list[str]] | None:
    try:
        idx = rr.load_index("products")
        return search.catalogue(idx) if idx is not None else None
    except Exception:                                  # noqa: BLE001 - the option lists are a convenience
        return None


@router.get("/products/filters")
def filters():
    options = _filter_options()
    if options is None:
        raise common.ApiError(503, "index_missing", "The product index is missing.",
                              "Build it with `uv run python -m rag.build_index --only products`.")
    return common.envelope({"filter_options": options})


@router.get("/products/search")
def search_products(q: str = Query(..., min_length=1, max_length=search.MAX_QUERY_CHARS), index_group: str | None = None,
                    product_group: str | None = None, product_type: str | None = None, colour_group: str | None = None,
                    k: int = Query(10, ge=1, le=search.MAX_K_ARTICLES)):
    given = {"index_group": index_group, "product_group": product_group, "product_type": product_type,
             "colour_group": colour_group}
    filters = {key: common.check_label(v, key) for key, v in given.items() if v}
    res = search.search_articles(q, filters or None, k)
    status = res["index_status"]
    if status["status"] == "missing":
        raise common.ApiError(503, "index_missing", status.get("warning", "The product index is missing."),
                              "Build it with `uv run python -m rag.build_index --only products`.")
    data = {"query": res["query"], "filters": res["filters"], "matching_articles": res.get("matching_articles"),
            "results": _with_descriptions(res["results"]),
            "filter_options": _filter_options(), "index_status": status}
    return common.envelope(data, res["notes"] + ([status["warning"]] if status.get("warning") else []))


@router.get("/products/similar/{article_id}")
def similar(article_id: str, k: int = Query(10, ge=1, le=search.MAX_K_ARTICLES)):
    if not search.ARTICLE_ID_RE.match(article_id or ""):
        raise common.ApiError(400, "invalid_input", "article_id must be digits only (the 10-character id, leading zero kept).")
    res = search.similar_articles(article_id, k)
    status = res["index_status"]
    if status["status"] == "missing":
        raise common.ApiError(503, "index_missing", status.get("warning", "The product index is missing."),
                              "Build it with `uv run python -m rag.build_index --only products`.")
    data = {"article_id": res["article_id"], "article": res["article"],
            "results": _with_descriptions(res["results"]),
            "index_status": status}
    return common.envelope(data, res["notes"] + ([status["warning"]] if status.get("warning") else []))
