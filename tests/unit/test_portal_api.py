"""Portal API unit tests: FastAPI TestClient with a fake context (no warehouse) and monkeypatched tool functions.

Every router function has a test here. The same endpoints run against the sample warehouse in
tests/integration/test_portal_api.py. Synthetic numbers only.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fdp_mcp import analysis, search, tools
from fdp_mcp import customers as cust
from fdp_mcp import reports as rep
from fdp_mcp.db import DatabaseError, QueryResult
from fdp_mcp.env import Settings, find_repo_root
from fdp_mcp.registry import load_registry
from fdp_mcp.tools import FdpError

from apps.portal import ask_ai, caveats, common
from apps.portal.main import create_app
from apps.portal.routers import customers as r_customers
from apps.portal.routers import overview as r_overview
from apps.portal.routers import products as r_products
from apps.portal.routers import reco as r_reco
from apps.portal.routers import trends as r_trends

ROOT = find_repo_root()
LONG = "a8491d5db933272dc99dfe8a0f50ad319b0c2495b730a5856f98cf44a5cfaf74"
HEX64 = re.compile(r"[0-9a-fA-F]{64}")


class FakeDb:
    """Dispatches on a SQL fragment; records (sql, params) so tests can assert values are bound."""

    def __init__(self, answers: dict[str, list[tuple]] | None = None):
        self.answers = answers or {}
        self.calls: list[tuple[str, list]] = []

    @property
    def last(self):
        """The last statement that was not the data_through lookup of the envelope."""
        return [c for c in self.calls if "max(data_through)" not in c[0]][-1]

    def query(self, sql, params=None, *, max_rows=None):
        self.calls.append((sql, list(params or [])))
        if "max(data_through)" in sql:
            return QueryResult(["m"], [(dt.date(2020, 9, 22),)])
        for frag, rows in self.answers.items():
            if frag in sql:
                if isinstance(rows, Exception):
                    raise rows
                return QueryResult(["c"], rows)
        return QueryResult(["c"], [])


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    reg = load_registry(ROOT / "semantic", [])
    settings = Settings(repo_root=ROOT, target="sample", duckdb_path=tmp_path / "none.duckdb")
    db = FakeDb()
    ctx = tools.Context(settings, reg, db, None)
    tools.set_context(ctx)
    monkeypatch.setattr(common, "ctx", lambda: ctx)
    monkeypatch.delenv("FDP_PORTAL_ALLOW_REVIEW", raising=False)
    monkeypatch.setenv("FDP_PORTAL_EVENTS_FILE", str(tmp_path / "events.yml"))
    yield ctx
    tools.set_context(None)


@pytest.fixture()
def client(fake):
    return TestClient(create_app(), raise_server_exceptions=False)


def ok(resp):
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"data", "meta"}
    assert set(body["meta"]) >= {"data_through", "as_of_date", "target", "synthetic", "caveats"}
    assert not HEX64.search(resp.text)
    return body


def err(resp, status, code=None):
    assert resp.status_code == status, resp.text
    e = resp.json()["error"]
    assert set(e) == {"code", "message", "hint"}
    if code:
        assert e["code"] == code
    return e


def weeks(n=30):
    start = dt.date(2020, 3, 2)
    out = []
    for i in range(n):
        s = start + dt.timedelta(days=7 * i)
        iso = s.isocalendar()
        out.append({"period": f"{iso[0]}-W{iso[1]:02d}", "period_start": s.isoformat(),
                    "period_end": (s + dt.timedelta(days=6)).isoformat(), "is_partial": i == n - 1})
    return out


def qm_rows(labels, metrics, extra=None, value="(All)"):
    return [{"period": lab, "period_start": "2020-01-01", "period_end": "2020-01-07", "is_partial": False, "value": value,
             "metrics": {m: (i + 1) * 10.0 + k for k, m in enumerate(metrics)}, **(extra or {})} for i, lab in enumerate(labels)]


# ------------------------------------------------------------------------------------------ common
def test_scrub_shortens_every_64_hex_string():
    out = common.scrub({"a": LONG, "b": [f"id {LONG} and {LONG}"], "n": 3})
    assert out == {"a": LONG[:8], "b": [f"id {LONG[:8]} and {LONG[:8]}"], "n": 3}
    assert common.scrub("x" * 70) == "x" * 70                       # not hex: untouched


def test_validators_refuse_injection_ish_input():
    for bad in ("sales; drop table x", "a b", "1sales", "x" * 80, "sales--"):
        with pytest.raises(common.ApiError) as e:
            common.check_ident(bad, "metric", required=True)
        assert e.value.status == 400
    with pytest.raises(common.ApiError):
        common.check_label("W1' OR '1'='1", "period")
    with pytest.raises(common.ApiError):
        common.check_date("2020-13-40", "start")
    assert common.check_label("2020-W38", "period") == "2020-W38"


def test_envelope_meta_and_error_shape(fake):
    body = common.envelope({"x": dt.date(2020, 1, 2)}, ["c", "c", ""], extra=1)
    assert body["data"] == {"x": "2020-01-02"}
    assert body["meta"] == {"data_through": "2020-09-22", "as_of_date": "2020-09-22", "target": "sample", "synthetic": True,
                            "caveats": ["C."], "extra": 1}
    assert common.error_body("c", f"id {LONG}", "h")["error"]["message"] == f"id {LONG[:8]}"


def test_portal_settings_from_env(monkeypatch):
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "1")
    monkeypatch.setenv("FDP_PORTAL_STATIC_DIR", "x/static")
    s = common.portal_settings()
    assert s.allow_review and s.static_dir == Path("x/static")
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "0")
    assert not common.portal_settings().allow_review


def test_resolve_customer_binds_the_prefix_and_rejects_bad_ones(fake):
    fake.db.answers["gold.dim_customer"] = [(LONG,)]
    assert common.resolve_customer("A8491D5D") == LONG
    sql, params = fake.db.last
    assert "a8491d5d" not in sql and params == ["a8491d5d"]
    for bad in ("a849", "a8491d5d' or 1=1", "zzzzzzzz", ""):
        with pytest.raises(common.ApiError) as e:
            common.resolve_customer(bad)
        assert e.value.status == 400
    fake.db.answers["gold.dim_customer"] = []
    with pytest.raises(common.ApiError) as e:
        common.resolve_customer("a8491d5d")
    assert e.value.status == 404
    fake.db.answers["gold.dim_customer"] = [(LONG,), ("a8491d5d" + "0" * 56,)]
    with pytest.raises(common.ApiError) as e:
        common.resolve_customer("a8491d5d")
    assert e.value.status == 400 and e.value.code == "ambiguous_customer"


# ------------------------------------------------------------------------------------------ errors and app wiring
def test_error_mapping(client, monkeypatch):
    def boom(exc):
        def f(*a, **k):
            raise exc
        return f
    monkeypatch.setattr(analysis, "get_trend", boom(FdpError("Unknown metric 'x'. Available metrics: ['sales'].")))
    err(client.get("/api/trends?metric=x&grain=week&start=2020-01-01&end=2020-02-01"), 400, "refused")
    monkeypatch.setattr(analysis, "get_trend", boom(FdpError("DuckDB file not found: x. Build it")))
    e = err(client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=2020-02-01"), 503, "unavailable")
    assert "dbt build" in e["hint"]
    monkeypatch.setattr(analysis, "get_trend", boom(DatabaseError("DuckDB file not found: x")))
    err(client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=2020-02-01"), 503, "warehouse_missing")
    monkeypatch.setattr(analysis, "get_trend", boom(DatabaseError("Query failed: secret detail")))
    e = err(client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=2020-02-01"), 500, "database_error")
    assert "secret" not in json.dumps(e)
    monkeypatch.setattr(analysis, "get_trend", boom(RuntimeError("secret detail")))
    e = err(client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=2020-02-01"), 500, "internal_error")
    assert "secret" not in json.dumps(e)
    err(client.get("/api/does-not-exist"), 404, "not_found")
    err(client.post("/api/status"), 405, "method_not_allowed")
    err(client.get("/api/products/top?limit=999"), 400, "invalid_input")


def test_no_cors_headers_and_static_index_fallback(client, tmp_path, monkeypatch):
    r = client.get("/api/status", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    static = tmp_path / "static"
    static.mkdir()
    monkeypatch.setenv("FDP_PORTAL_STATIC_DIR", str(static))
    c = TestClient(create_app())
    assert "front end is not built" in c.get("/").json()["data"]["message"]
    (static / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    (static / "app.js").write_text("1", encoding="utf-8")
    assert c.get("/").text == "<html>ok</html>"
    assert c.get("/app.js").text == "1"                                  # the mount serves assets
    assert c.get("/api/status").status_code == 200                       # the mount does not shadow the API


def test_request_log_has_no_query_string(client, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="fdp.portal"):
        client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=bad")
        client.get("/api/reco/customer/a8491d5d")
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "/api/trends" in text and "metric=" not in text and "a8491d5d" not in text


# ------------------------------------------------------------------------------------------ status, overview, metrics
def test_status(client, monkeypatch):
    monkeypatch.setattr(ask_ai, "ask_status", lambda: {"configured": False, "model": "m", "daily_limit": 50, "used_today": 0})
    d = ok(client.get("/api/status"))["data"]
    assert d["ask_ai"]["configured"] is False and d["review_actions_enabled"] is False
    assert d["tools"]["count"] >= 20 and d["metrics"]["certified"] > 0 and d["metrics"]["draft"] >= 0
    assert d["warehouse"]["available"] is False and d["as_of_date"] is None          # fake warehouse file does not exist
    assert d["version"]["api"] == "1" and d["synthetic"] is True
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "1")
    assert ok(client.get("/api/status"))["data"]["review_actions_enabled"] is True


def test_overview_tiles_series_alerts_freshness(client, monkeypatch):
    wk = weeks(30)
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": wk})
    labels_seen = {}
    kpis = ["sales", "units", "visits", "active_customers", "online_share"]
    info = [{"id": i, "label": i.title(), "unit": "%" if i == "online_share" else "units", "additivity": "additive",
             "status": "certified", **({"percent": True} if i == "online_share" else {})} for i in kpis]

    def qm(metrics, ptype, periods, breakdown=None, **kw):
        labels_seen["p"] = periods
        rows = [{"period": p, "period_start": "2020-01-01", "period_end": "2020-01-07", "is_partial": False, "value": "(All)",
                 "metrics": {"sales": 100.0 + k, "units": 50 + k, "visits": 40 + k, "active_customers": 30 + k,
                             "online_share": 0.30 + 0.01 * k}} for k, p in enumerate(periods)]
        return {"data": rows, "metrics": info, "data_through": "2020-09-22",
                "notes": ["CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed", "Money values are a price index"]}
    monkeypatch.setattr(tools, "query_metrics", qm)
    monkeypatch.setattr(tools, "list_alerts", lambda *a, **k: {"as_of_date": "2020-09-22", "alerts": [
        {"id": "A1:x", "rule": "A1", "severity": "info", "title": "t"},
        {"id": "A9:y", "rule": "A9", "severity": "warning", "title": "shift"}]})
    body = ok(client.get("/api/overview"))
    d = body["data"]
    assert len(labels_seen["p"]) == 26 and labels_seen["p"][-1] == wk[-2]["period"]          # complete weeks only
    t = {k["id"]: k for k in d["kpis"]}
    assert t["sales"]["value"] == 125.0 and t["sales"]["previous"] == 124.0 and t["sales"]["abs_change"] == 1.0
    assert t["sales"]["pct_change"] == round(1 / 124 * 100, 2) and t["sales"]["direction"] == "up"
    assert t["online_share"]["change_display"] == "+1.0 pp" and t["online_share"]["note"] == caveats.CATALOGUE["BR05"]
    assert t["sales"]["note"] is None and t["online_share"]["display"] == "55.0%"
    assert len(d["sales_series"]["points"]) == 26 and d["annotations"] == []
    assert d["open_alerts"]["count"] == 1 and d["open_alerts"]["by_rule"] == {"A5": 0, "A9": 1, "A10": 0}
    f = d["freshness"]
    assert f["partial_week"] == wk[-1]["period"] and "2020-09-22" in f["statement"] and f["last_complete_week"] == wk[-2]["period"]
    assert caveats.CATALOGUE["BR05"] in body["meta"]["caveats"]


def test_overview_annotations_come_from_events_yml_with_a_week(tmp_path, fake):
    (tmp_path / "events.yml").write_text(
        "events:\n  - start: 2020-01-09\n    label: inside\n  - start: 2019-01-01\n    label: outside\n", encoding="utf-8")
    points = [{"period": "2020-W01", "period_start": "2019-12-30", "period_end": "2020-01-05"},
              {"period": "2020-W02", "period_start": "2020-01-06", "period_end": "2020-01-12"}]
    got = r_overview.annotations(points)
    assert [(a["label"], a["period"]) for a in got] == [("inside", "2020-W02")]
    assert got[0]["kind"] == "annotation, not from the data"


def test_overview_needs_two_weeks(client, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": weeks(1)})
    err(client.get("/api/overview"), 503, "no_data")


def test_metrics_catalog_lists_certified_with_trend_options(client, fake):
    d = ok(client.get("/api/metrics"))["data"]
    doms = {x["domain"]: x for x in d["domains"]}
    assert set(doms) >= {"sales", "customer", "product", "reco"}
    sales = {m["id"]: m for m in doms["sales"]["metrics"]}
    assert all(m["status"] == "certified" for x in d["domains"] for m in x["metrics"])
    assert sales["sales"]["trend"]["grains"] == ["day", "week", "month"]
    assert {x["id"] for x in sales["sales"]["trend"]["dimensions"]} >= {"sales_channel", "age_band"}
    assert sales["active_customers"]["trend"]["grains"] == ["week", "month"]           # distinct count: no daily series
    assert all(not m["trend"]["available"] for m in doms["reco"]["metrics"])


# ------------------------------------------------------------------------------------------ trends
def test_trends_passes_validated_arguments_and_returns_annotations(client, monkeypatch, tmp_path):
    seen = {}

    def gt(metric, grain, start, end, dim, domain):
        seen.update(metric=metric, grain=grain, start=start, end=end, dim=dim, domain=domain)
        return {"domain": domain, "metric": metric, "grain": grain, "range": {"start": start, "end": end}, "dimension": dim,
                "source": "daily mart", "series": [{"period": "2020-W10", "value": 1.0}], "summary": {},
                "metrics": [{"id": metric, "status": "certified"}], "notes": ["n1"]}
    monkeypatch.setattr(analysis, "get_trend", gt)
    (tmp_path / "events.yml").write_text(
        "events:\n  - start: 2020-03-16\n    end: 2020-06-01\n    label: Closure window\n    note: user note\n"
        "  - start: 2019-01-01\n    label: outside\n  - label: no date\n", encoding="utf-8")
    d = ok(client.get("/api/trends?metric=sales&grain=WEEK&start=2020-03-02&end=2020-09-22&dim=sales_channel"))["data"]
    assert seen == {"metric": "sales", "grain": "week", "start": "2020-03-02", "end": "2020-09-22", "dim": "sales_channel",
                    "domain": "sales"}
    assert d["metric_info"]["id"] == "sales" and d["series"][0]["period"] == "2020-W10"
    assert d["annotations"] == [{"start": "2020-03-16", "end": "2020-06-01", "label": "Closure window", "note": "user note",
                                 "kind": "annotation, not from the data"}]
    for bad in ("metric=sales%3Bdrop&grain=week&start=2020-01-01&end=2020-02-01",
                "metric=sales&grain=week&start=yesterday&end=2020-02-01",
                "metric=sales&grain=week&start=2020-01-01", "metric=sales&grain=w%27--&start=2020-01-01&end=2020-02-01"):
        assert client.get("/api/trends?" + bad).status_code == 400


def test_events_yml_shipped_is_empty_and_loads():
    import yaml
    raw = yaml.safe_load((ROOT / "apps" / "portal" / "events.yml").read_text(encoding="utf-8"))
    assert raw == {"events": []}
    assert r_trends.load_annotations(dt.date(2020, 1, 1), dt.date(2020, 12, 31)) is not None


# ------------------------------------------------------------------------------------------ customers
def test_customer_segments(client, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": weeks(3)[:2] if p == "month" else []})
    calls = []

    def qm(metrics, ptype, periods, breakdown=None, domain=None, **kw):
        calls.append((ptype, periods, breakdown, domain))
        rows = qm_rows(["LTD" if ptype == "ltd" else periods[0]], metrics, value=breakdown or "(All)")
        return {"data": rows, "metrics": [{"id": m} for m in metrics], "notes": ["n"]}
    monkeypatch.setattr(tools, "query_metrics", qm)
    d = ok(client.get("/api/customers/segments"))["data"]
    assert [x["id"] for x in d["dimensions"]] == list(r_customers.DIMENSIONS)
    assert d["periods"]["ltd"] == "LTD" and d["total"]["ltd"]["active_customers"] == 10.0
    assert all(c[3] == "customer" for c in calls) and ("month", [weeks(3)[1]["period"]], "age_band", "customer") in calls
    assert "active_customers" in d["dimensions"][0]["ltd"][0]


def test_customer_cohort_matrix_and_partial_flags(client, fake):
    fake.db.answers["mart_customer_cohort"] = [
        (dt.date(2020, 7, 1), 0, 100, 100, False), (dt.date(2020, 7, 1), 1, 100, 40, False), (dt.date(2020, 7, 1), 2, 100, 30, True),
        (dt.date(2020, 8, 1), 0, 50, 50, True)]
    d = ok(client.get("/api/customers/cohort"))["data"]
    assert d["months"] == [0, 1, 2]
    jul, aug = d["cohorts"]
    assert jul["cohort_month"] == "2020-07" and jul["cohort_size"] == 100 and jul["is_partial"] is False
    assert [c["retention"] for c in jul["cells"]] == [1.0, 0.4, 0.3] and jul["cells"][2]["is_partial"] is True
    assert aug["is_partial"] is True
    sql, params = fake.db.last
    assert params == [] and sql == r_customers.COHORT_SQL


# ------------------------------------------------------------------------------------------ products
def test_products_concentration(client, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": [{"period": "2020-07"}, {"period": "2020-08"}]})
    monkeypatch.setattr(tools, "query_metrics", lambda m, p, periods, b=None, domain=None, **k: {
        "data": [{"period": x, "period_start": "a", "period_end": "b", "is_partial": False, "metrics": {
            "top1pct_concentration": 0.12, "articles_sold": 1500}, "display": {"top1pct_concentration": "12.0%"}} for x in periods],
        "metrics": [], "notes": []})
    d = ok(client.get("/api/products/concentration"))["data"]
    assert d["series"][0] == {"period": "2020-07", "period_start": "a", "period_end": "b", "is_partial": False,
                              "top1pct_concentration": 0.12, "articles_sold": 1500, "display": "12.0%"}


def test_products_lifecycle_pools_sales_over_active_articles(client, fake):
    fake.db.answers["mart_product_lifecycle"] = [(0, "Ladieswear", 30.0, 60, 90, 5), (1, "Ladieswear", 10.0, 20, 30, 5),
                                                 (0, "Sport", 2.0, 4, 6, 3)]
    d = ok(client.get("/api/products/lifecycle?max_weeks=10"))["data"]
    lad = next(g for g in d["index_groups"] if g["index_group"] == "Ladieswear")
    assert lad["points"][0]["sales_per_active_article"] == 0.5 and lad["points"][1]["launch_cohorts"] == 5
    assert fake.db.last[1] == [10]
    assert client.get("/api/products/lifecycle?max_weeks=999").status_code == 400


def test_products_top_binds_dates_and_limit(client, fake, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": weeks(4)})
    fake.db.answers["fact_sales_line"] = [("0123456789", "Zane dress", "Ladieswear", "Dress", "Black", 5.5, 90, 0.07)]
    d = ok(client.get("/api/products/top?period_type=week&limit=5"))["data"]
    a = d["articles"][0]
    assert a["article_id"] == "0123456789" and a["units"] == 90 and a["rank"] == 1 and d["period"] == weeks(4)[-2]["period"]
    sql, params = fake.db.last
    assert params == [weeks(4)[-2]["period_start"], weeks(4)[-2]["period_end"], 5] and "customer" not in sql.lower()
    d = ok(client.get(f"/api/products/top?period={weeks(4)[-1]['period']}"))["data"]
    assert d["is_partial"] is True and d["period_type"] == "week"
    assert [p["period"] for p in d["periods"]] == [p["period"] for p in weeks(4)]
    err(client.get("/api/products/top?period=2099-W01"), 400, "unknown_period")
    err(client.get("/api/products/top?period=x%27%20OR%201=1"), 400, "invalid_input")
    err(client.get("/api/products/top?period_type=day"), 400, "invalid_input")
    err(client.get("/api/products/top?limit=26"), 400, "invalid_input")


def test_products_top_defaults_to_latest_complete_month(client, fake, monkeypatch):
    months = [{"period": p, "period_start": f"{p}-01", "period_end": f"{p}-28", "is_partial": p == "2020-09"}
              for p in ("2020-07", "2020-08", "2020-09")]
    asked = []
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: asked.append(p) or {"data": months})
    d = ok(client.get("/api/products/top"))["data"]
    assert asked == ["month"] and d["period_type"] == "month" and d["period"] == "2020-08" and len(d["periods"]) == 3


def test_products_filters(client, monkeypatch):
    monkeypatch.setattr(r_products, "_filter_options", lambda: {"index_group": ["Ladieswear"]})
    assert ok(client.get("/api/products/filters"))["data"] == {"filter_options": {"index_group": ["Ladieswear"]}}
    monkeypatch.setattr(r_products, "_filter_options", lambda: None)
    err(client.get("/api/products/filters"), 503, "index_missing")


def test_products_description_snippet(fake):
    fake.db.answers["detail_desc"] = [("0000000001", "word " * 100), ("0000000002", None), ("0000000003", " Short\n text ")]
    got = r_products._with_descriptions([{"article_id": f"000000000{i}", "score_parts": {}} for i in range(1, 5)])
    assert len(got[0]["description"]) <= 200 and got[0]["description"].endswith("\u2026")
    assert [g["description"] for g in got[1:]] == [None, "Short text", None]
    assert "score_parts" not in got[0] and fake.db.last[1] == [f"000000000{i}" for i in range(1, 5)]


def test_products_search_and_similar(client, fake, monkeypatch):
    status_ok = {"index": "products", "status": "ok", "count": 2000}
    seen = {}

    def sa(q, filters, k):
        seen.update(q=q, filters=filters, k=k)
        return {"query": q, "filters": filters or {}, "matching_articles": 5, "k": k, "index_status": status_ok, "notes": ["n"],
                "results": [{"article_id": "0171186002", "product_name": "Zane dress", "score": 0.1, "score_parts": {"bm25": 1}}]}
    monkeypatch.setattr(search, "search_articles", sa)
    monkeypatch.setattr(r_products, "_filter_options", lambda: {"index_group": ["Ladieswear"]})
    d = ok(client.get("/api/products/search?q=black%20dress&index_group=Ladieswear&k=3"))["data"]
    assert seen == {"q": "black dress", "filters": {"index_group": "Ladieswear"}, "k": 3}
    assert d["results"] == [{"article_id": "0171186002", "product_name": "Zane dress", "score": 0.1,        # score_parts dropped
                             "description": None}]
    assert d["filter_options"] == {"index_group": ["Ladieswear"]}
    assert client.get("/api/products/search").status_code == 400                                             # q required
    assert client.get("/api/products/search?q=x&index_group=a%27%3B--").status_code == 400
    assert client.get("/api/products/search?q=x&k=500").status_code == 400
    monkeypatch.setattr(search, "search_articles", lambda *a, **k: {"index_status": {"status": "missing", "warning": "not built"}})
    e = err(client.get("/api/products/search?q=dress"), 503, "index_missing")
    assert "rag.build_index" in e["hint"]

    monkeypatch.setattr(search, "similar_articles", lambda aid, k: {
        "article_id": aid, "article": {"article_id": aid}, "index_status": status_ok, "notes": [],
        "results": [{"article_id": "0000000002", "score": 0.5, "score_parts": {}}]})
    d = ok(client.get("/api/products/similar/0171186002?k=2"))["data"]
    assert d["article_id"] == "0171186002" and d["results"][0]["article_id"] == "0000000002"
    err(client.get("/api/products/similar/abc"), 400, "invalid_input")

    def unknown(aid, k):
        raise FdpError(f"article_id {aid!r} is not in the product catalogue (2000 articles).")
    monkeypatch.setattr(search, "similar_articles", unknown)
    err(client.get("/api/products/similar/0171186002"), 404, "not_found")
    monkeypatch.setattr(search, "similar_articles", lambda aid, k: {"index_status": {"status": "missing"}, "article_id": aid})
    err(client.get("/api/products/similar/0171186002"), 503, "index_missing")


# ------------------------------------------------------------------------------------------ reco
def test_reco_overview(client, monkeypatch):
    lab = "2020-09-16..2020-09-22 (cutoff 2020-09-15)"
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": [
        {"period": lab, "period_start": "2020-09-16", "period_end": "2020-09-22", "is_partial": False}]})
    ms = {"map_at_12": 0.02, "recall_at_12": 0.06, "coverage": 0.5, "repurchase_share": 0.4, "lift_vs_popularity_map": 1.1,
          "customers_evaluated": 840}

    def qm(metrics, ptype, periods, breakdown=None, domain=None, **kw):
        assert domain == "reco" and ptype == "validation_window" and periods == [lab]
        rows = [{"period": lab, "value": breakdown or "(All)", "keys": {"model": m}, "metrics": ms} for m in ("blend", "popularity")]
        return {"data": rows, "metrics": [{"id": "map_at_12"}], "notes": ["note"]}
    monkeypatch.setattr(tools, "query_metrics", qm)
    monkeypatch.setattr(tools, "list_alerts", lambda *a, **k: {"rules": {"A10": {"status": "ok", "fired": False,
                         "blend_map_at_12": 0.02, "popularity_map_at_12": 0.019, "segments_below_popularity": 3,
                         "evidence": [{"segment": "55+"}]}}, "alerts": []})
    body = ok(client.get("/api/reco/overview"))
    d = body["data"]
    assert d["evaluation"] == {"label": lab, "window_start": "2020-09-16", "window_end": "2020-09-22",
                               "cutoff_date": "2020-09-15", "runs_available": 1}
    assert [m["model"] for m in d["models"]] == ["popularity", "blend"] and d["models"][0]["metrics"]["customers_evaluated"] == 840
    assert [b["id"] for b in d["breakdowns"]] == list(r_reco.BREAKDOWNS) and d["a10"]["fired"] is False
    assert d["caveat"] == caveats.CATALOGUE["synthetic"] + " " + caveats.CATALOGUE["offline"]
    assert body["meta"]["caveats"][:2] == [caveats.CATALOGUE["synthetic"], caveats.CATALOGUE["offline"]]


def test_reco_customers_deterministic_sample(client, fake):
    fake.db.answers["reco_predictions"] = [(LONG, "25-34", 9), ("b" * 64, "<25", 4)]
    d = ok(client.get("/api/reco/customers"))["data"]
    assert d["customers"] == [{"customer": LONG[:8], "age_band": "25-34", "visits": 9}, {"customer": "bbbbbbbb", "age_band": "<25", "visits": 4}]
    sql, params = fake.db.last
    assert "md5(" in sql and "ORDER BY p.h" in sql and params == [r_reco.MIN_VISITS, r_reco.SAMPLE]
    assert "random" not in sql.lower()


def test_reco_customer_resolves_prefix_and_never_returns_full_id(client, fake, monkeypatch):
    fake.db.answers["gold.dim_customer"] = [(LONG,)]
    got = {}
    monkeypatch.setattr(cust, "get_customer_profile", lambda cid: got.setdefault("p", cid) and {
        "customer_id": cid, "attributes": {"age_band": "55+"}, "purchases": {"visits": 1, "sales": 0.05}, "channels": [],
        "preferred_channel": "store", "flags": {"is_active": True}, "top_product_groups": [{"value": "Underwear"}],
        "notes": [f"customer {cid} note"]})
    monkeypatch.setattr(cust, "recommend_for_customer", lambda cid, k: {
        "customer_id": cid, "model": "blend", "run_id": "r1", "k": k, "notes": [], "data": [
            {"rank": 1, "article_id": "0579867001", "score": 0.14, "reason": "repurchase", "reason_detail": "d",
             "product_name": "Saga bra"}]})
    body = ok(client.get("/api/reco/customer/a8491d5d"))
    assert got["p"] == LONG
    d = body["data"]
    assert d["customer"] == "a8491d5d" and d["recommendations"]["items"][0]["article_id"] == "0579867001"
    assert d["attributes"]["age_band"] == "55+" and "top_product_groups" in d["top"]
    err(client.get("/api/reco/customer/zzzz"), 400, "invalid_input")
    fake.db.answers["gold.dim_customer"] = []
    err(client.get("/api/reco/customer/deadbeef"), 404, "unknown_customer")
    fake.db.answers["gold.dim_customer"] = [(LONG,), ("a8491d5d" + "1" * 56,)]
    err(client.get("/api/reco/customer/a8491d5d"), 400, "ambiguous_customer")


# ------------------------------------------------------------------------------------------ platform and catalog
def mini_manifest():
    def n(uid, name, schema, rtype="model", tags=(), mat="table", cols=None, fqn=None):
        return {"unique_id": uid, "name": name, "schema": schema, "resource_type": rtype, "tags": list(tags), "fqn": fqn or ["fdp", schema, name],
                "config": {"materialized": mat}, "columns": cols or {}, "description": f"{name} desc", "meta": {"grain": "g"}}
    return {"metadata": {"generated_at": "2026-01-01T00:00:00Z"},
            "nodes": {
                "model.fdp.transactions": n("model.fdp.transactions", "transactions", "silver", cols={
                    "price": {"description": "d", "data_type": "double", "meta": {"business_name": "Price", "source_column": "price"}}},
                    fqn=["fdp", "silver", "hm", "transactions"]),
                "model.fdp.fact_sales_line": n("model.fdp.fact_sales_line", "fact_sales_line", "gold", tags=["gold"]),
                "model.fdp.mart_x_metrics_period": n("model.fdp.mart_x_metrics_period", "mart_x_metrics_period", "gold", tags=["gold", "sales"]),
                "model.fdp.mart_x_period": n("model.fdp.mart_x_period", "mart_x_period", "gold", tags=["gold", "sales"]),
                "seed.fdp.ref": n("seed.fdp.ref", "ref", "silver", rtype="seed")},
            "sources": {"source.fdp.hm.transactions": {"unique_id": "source.fdp.hm.transactions", "name": "transactions", "source_name": "hm",
                                                       "resource_type": "source", "schema": "hm", "tags": [], "fqn": ["fdp", "hm", "transactions"],
                                                       "meta": {"external_location": "read_parquet('warehouse/data/sample/transactions.parquet')"}}},
            "parent_map": {"model.fdp.transactions": ["source.fdp.hm.transactions"],
                           "model.fdp.fact_sales_line": ["model.fdp.transactions"],
                           "model.fdp.mart_x_metrics_period": ["model.fdp.fact_sales_line", "model.fdp.mart_x_period"],
                           "model.fdp.mart_x_period": []}}


def test_platform_overview_sections(client, fake, tmp_path, monkeypatch):
    from apps.portal.routers import platform_info as pi
    root = tmp_path / "repo"
    (root / "warehouse" / "dbt" / "target").mkdir(parents=True)
    (root / "warehouse" / "data" / "sample").mkdir(parents=True)
    (root / "evals" / "sales").mkdir(parents=True)
    (root / "warehouse" / "dbt" / "target" / "manifest.json").write_text(json.dumps(mini_manifest()), encoding="utf-8")
    results = [{"unique_id": "model.fdp.transactions", "status": "success"}, {"unique_id": "test.fdp.not_null_a.123", "status": "pass"},
               {"unique_id": "test.fdp.unique_b.456", "status": "fail", "message": "Got 2 results"}]
    (root / "warehouse" / "dbt" / "target" / "run_results.json").write_text(json.dumps({
        "metadata": {"generated_at": "2026-01-01T01:00:00Z"}, "elapsed_time": 3.5, "args": {"which": "build"}, "results": results}), encoding="utf-8")
    (root / "warehouse" / "data" / "sample" / "sample_manifest.json").write_text(json.dumps({
        "synthetic": True, "date_range": {"min": "2018-09-20", "max": "2020-09-22"}, "row_counts": {"transactions": 3},
        "files": {"transactions.parquet": {"rows": 3, "bytes": 10, "sha256": "ab" * 32}}}), encoding="utf-8")
    (root / "evals" / "sales" / "golden_questions.yml").write_text("questions:\n  - id: a\n  - id: b\n", encoding="utf-8")
    monkeypatch.setattr(common, "repo_root", lambda: root)
    d = ok(client.get("/api/platform"))["data"]
    ids = {n["label"]: n for n in d["lineage"]["nodes"]}
    assert ids["transactions"]["layer"] == "silver" and ids["mart_x_metrics_period"]["kind"] == "mart" and ids["mart_x_metrics_period"]["domain"] == "sales"
    assert ids["hm.transactions"]["layer"] == "source" and ids["ref"]["layer"] == "seed"
    assert {"source": "model.fdp.transactions", "target": "model.fdp.fact_sales_line"} in d["lineage"]["edges"]
    t = d["tests"]
    assert t["by_status"] == {"success": 1, "pass": 1, "fail": 1} and t["tests"]["total"] == 2 and t["failing_count"] == 1
    assert t["failing"][0]["status"] == "fail" and t["generated_at"] == "2026-01-01T01:00:00Z"
    assert d["data_manifest"]["files"] == [{"file": "transactions.parquet", "rows": 3, "bytes": 10, "hash_prefix": "abababababab"}]
    assert d["golden_questions"] == {"files": [{"file": "evals/sales/golden_questions.yml", "area": "sales", "questions": 2}], "total": 2}
    assert len(d["tools"]) >= 20 and all(x["name"] and x["description"] for x in d["tools"])
    assert d["definitions"]["coverage_pct"] is not None and "present" in d["index"]
    assert pi.build_lineage(mini_manifest())["counts"]["gold"] == 3


def test_platform_degrades_when_files_are_missing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(common, "repo_root", lambda: tmp_path)
    body = ok(client.get("/api/platform"))
    assert body["data"]["lineage"] is None and body["data"]["tests"] is None and body["data"]["data_manifest"] is None
    assert any("data build summary is missing" in c for c in body["meta"]["caveats"])


def test_catalog_metrics_dimensions_rules_glossary(client):
    d = ok(client.get("/api/catalog"))["data"]
    m = {(x["domain"], x["id"]): x for x in d["metrics"]}
    s = m[("sales", "online_share")]
    assert s["formula"] == "online_sales / sales" and s["additivity"] == "ratio" and s["status"] == "certified"
    assert {"id", "label", "formula", "depends_on", "additivity", "status", "description", "unit", "domain"} <= set(s)
    assert any(r["id"] == "BR05" and r["confirmed"] is False for r in d["rules"])
    assert d["glossary"] and d["dimensions"]


def test_catalog_lineage_chain_and_404s(client, monkeypatch):
    from apps.portal.routers import catalog as cat
    man = mini_manifest()
    man["nodes"]["model.fdp.mart_sales_metrics_period"] = man["nodes"].pop("model.fdp.mart_x_metrics_period") | {
        "unique_id": "model.fdp.mart_sales_metrics_period", "name": "mart_sales_metrics_period"}
    man["parent_map"]["model.fdp.mart_sales_metrics_period"] = man["parent_map"].pop("model.fdp.mart_x_metrics_period")
    monkeypatch.setattr(cat, "load_manifest", lambda root: man)
    d = ok(client.get("/api/catalog/lineage/sales/sales"))["data"]
    assert d["components"][0]["mart_table"] == "gold.mart_sales_metrics_period" and d["components"][0]["mart_column"] == "sales"
    assert [g["name"] for g in d["gold_models"]] == ["fact_sales_line"]                    # other marts excluded
    price = next(s for s in d["silver_columns"] if s["column"] == "silver.transactions.price")
    assert price["source"] == {"source": "hm.transactions", "file": "transactions.parquet", "column": "price"}
    assert d["chain"][0] == "metric sales.sales" and any(c.startswith("source transactions.parquet:price") for c in d["chain"])
    ratio = ok(client.get("/api/catalog/lineage/sales/online_share"))["data"]
    assert [c["metric"] for c in ratio["components"]] == ["online_sales", "sales"]
    err(client.get("/api/catalog/lineage/sales/nope"), 404, "unknown_metric")
    err(client.get("/api/catalog/lineage/nodomain/sales"), 404, "unknown_domain")
    err(client.get("/api/catalog/lineage/sales/sales%3Bdrop"), 400, "invalid_input")
    monkeypatch.setattr(cat, "load_manifest", lambda root: None)
    err(client.get("/api/catalog/lineage/sales/sales"), 503, "manifest_missing")


# ------------------------------------------------------------------------------------------ question board
def test_question_trees_and_domain_choice(client):
    d = ok(client.get("/api/questions/trees"))["data"]["trees"]
    t = {x["id"]: x for x in d}
    assert t["why_sales_changed"]["domain"] == "sales" and t["why_sales_changed"]["runnable"] is True
    assert t["why_new_customers_changed"]["domain"] == "customer"
    assert t["where_reco_underperforms"]["runnable"] is False and t["where_reco_underperforms"]["reason"]
    assert [b["by"] for b in t["why_sales_changed"]["branches"]][:2] == ["sales_channel", "index_group"]


def test_question_run_calls_analyze_rca_along_the_tree(client, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": weeks(5)})
    seen = {}

    def rca(metric, ptype, p1, p2, tree=None, dims=None, domain="sales", **kw):
        seen.update(metric=metric, ptype=ptype, p1=p1, p2=p2, tree=tree, domain=domain)
        return {"domain": domain, "metric": metric, "period_type": ptype, "p1": {"period": p1}, "p2": {"period": p2},
                "total_change": {"p1": 2.0, "p2": 1.0, "abs": -1.0, "pct": -50.0},
                "branches": [{"dimension": "sales_channel", "kind": "contribution",
                              "top_drivers": [{"value": f"v{i}", "explains_pct": 10} for i in range(7)], "explains_pct": 10}],
                "stopped_because": "x", "caveats": ["BR05 caveat"], "notes": [], "metrics": [{"id": metric}]}
    monkeypatch.setattr(analysis, "analyze_rca", rca)
    body = ok(client.get("/api/questions/run?tree=why_sales_changed"))
    assert seen["tree"] == "why_sales_changed" and seen["metric"] == "sales" and seen["p1"] == weeks(5)[-3]["period"] and seen["p2"] == weeks(5)[-2]["period"]
    b = body["data"]["branches"][0]
    assert b["question"] == "Did the change come from stores or online?" and len(b["top_drivers"]) == 5
    assert caveats.CATALOGUE["BR05"] in body["meta"]["caveats"]
    ok(client.get("/api/questions/run?tree=why_new_customers_changed&p1=2020-W10&p2=2020-W11&period_type=week"))
    assert seen["domain"] == "customer" and seen["p1"] == "2020-W10"
    err(client.get("/api/questions/run?tree=nope"), 404, "unknown_tree")
    err(client.get("/api/questions/run?tree=why_sales_changed&period_type=day"), 400, "invalid_input")
    err(client.get("/api/questions/run?tree=x%3By"), 400, "invalid_input")
    err(client.get("/api/questions/run?tree=why_sales_changed&p1=a%27b"), 400, "invalid_input")

    def refuse(*a, **k):
        raise FdpError("analyze_rca refuses reco: no daily grain")
    monkeypatch.setattr(analysis, "analyze_rca", refuse)
    err(client.get("/api/questions/run?tree=where_reco_underperforms&p1=a&p2=b"), 400, "refused")


# ------------------------------------------------------------------------------------------ reports
REPORT = """---
title: "T"
question: "Q?"
skill: analysis-x
created: 2026-12-07
data_through: 2020-09-22
generated_by: claude (analyst agent)
status: draft
reviewer: null
evidence: []
---
# Body
Hello.
"""


@pytest.fixture()
def reports_dir(tmp_path, monkeypatch):
    d = tmp_path / "reports"
    d.mkdir()
    (d / "2026-01-01-demo.md").write_text(REPORT, encoding="utf-8")
    monkeypatch.setenv("FDP_REPORTS_DIR", str(d))
    return d


def test_reports_list_and_detail(client, reports_dir, monkeypatch):
    monkeypatch.setattr(rep, "precheck", lambda path, rerun=True, **k: rep.Result(str(path), errors=["e1"], warnings=["w1"], reran=rerun))
    rows = ok(client.get("/api/reports"))["data"]["reports"]
    assert rows[0]["file"] == "2026-01-01-demo.md" and rows[0]["status"] == "draft" and rows[0]["precheck"]["ok"] is False
    d = ok(client.get("/api/reports/2026-01-01-demo.md"))["data"]
    assert d["front_matter"]["title"] == "T" and d["body"].strip().startswith("# Body") and d["precheck"]["reran"] is True
    assert d["precheck"]["errors"] == ["e1"] and d["review_enabled"] is False
    assert client.get("/api/reports/2026-01-01-demo").status_code == 200                # name without .md
    err(client.get("/api/reports/missing.md"), 404, "unknown_report")
    err(client.get("/api/reports/..%2Fsecret.md"), 404)                                  # path tricks never reach the file system
    err(client.get("/api/reports/a%20b"), 400, "invalid_input")


def test_review_is_off_by_default_and_a_tripwire_when_on(client, reports_dir, monkeypatch):
    e = err(client.post("/api/reports/2026-01-01-demo.md/review", json={"reviewer": "Jane Doe"}), 403, "review_disabled")
    assert "FDP_PORTAL_ALLOW_REVIEW=1" in e["hint"] and "tripwire" in e["hint"]
    assert "status: draft" in (reports_dir / "2026-01-01-demo.md").read_text(encoding="utf-8")
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "1")
    err(client.post("/api/reports/2026-01-01-demo.md/review", json={}), 400, "invalid_input")
    err(client.post("/api/reports/nope.md/review", json={"reviewer": "Jane Doe"}), 404, "unknown_report")
    err(client.post("/api/reports/2026-01-01-demo.md/review", json={"reviewer": "claude"}), 400, "review_refused")   # an agent name
    body = ok(client.post("/api/reports/2026-01-01-demo.md/review", json={"reviewer": "Jane Doe"}))
    assert body["data"]["previous_status"] == "draft" and body["data"]["status"] == "reviewed"
    parsed = rep.parse_report(reports_dir / "2026-01-01-demo.md")                       # YAML loads back
    assert parsed.meta["status"] == "reviewed" and parsed.meta["reviewer"] == "Jane Doe" and parsed.meta["content_hash"]


def test_review_published_needs_passing_precheck(client, reports_dir, monkeypatch):
    monkeypatch.setenv("FDP_PORTAL_ALLOW_REVIEW", "1")
    path = reports_dir / "2026-01-01-demo.md"
    path.write_text(REPORT.replace("status: draft", "status: reviewed"), encoding="utf-8")
    monkeypatch.setattr(rep, "precheck", lambda p, **k: rep.Result(str(p), errors=["bad number"], reran=True))
    e = err(client.post("/api/reports/2026-01-01-demo.md/review", json={"reviewer": "Jane Doe"}), 400, "review_refused")
    assert "pre-check" in e["message"] and "status: reviewed" in path.read_text(encoding="utf-8")
    path.write_text(REPORT.replace("status: draft", "status: published"), encoding="utf-8")
    err(client.post("/api/reports/2026-01-01-demo.md/review", json={"reviewer": "Jane Doe"}), 400, "no_transition")


# ------------------------------------------------------------------------------------------ alerts and ask
def test_alerts_default_and_replay_validation(client, monkeypatch):
    monkeypatch.setattr(tools, "list_periods", lambda d, p, **k: {"data": [{"period_start": "2018-09-20"}]})
    seen = {}

    def la(as_of=None, lookback_weeks=8, **k):
        seen.update(as_of=as_of, lb=lookback_weeks)
        return {"as_of_date": as_of or "2020-09-22", "data_as_of_date": "2020-09-22", "clock": "frozen", "lookback_weeks": lookback_weeks,
                "alerts": [{"id": "A9:x", "rule": "A9"}], "rules": {"A9": {"status": "ok"}}}
    monkeypatch.setattr(tools, "list_alerts", la)
    d = ok(client.get("/api/alerts"))["data"]
    assert seen == {"as_of": None, "lb": 8} and d["alerts"][0]["rule"] == "A9"
    assert ok(client.get("/api/alerts?as_of=2020-08-31&lookback_weeks=4"))["data"]["as_of_date"] == "2020-08-31" and seen["lb"] == 4
    err(client.get("/api/alerts?as_of=2020-09-23"), 400, "invalid_input")                # after the data end
    err(client.get("/api/alerts?as_of=2018-01-01"), 400, "invalid_input")                # before the data start
    err(client.get("/api/alerts?as_of=tomorrow"), 400, "invalid_input")
    err(client.get("/api/alerts?lookback_weeks=0"), 400, "invalid_input")


def test_ask_is_404_unless_configured_and_maps_errors(client, monkeypatch):
    st = {"configured": False, "model": "m", "daily_limit": 5, "used_today": 0}
    monkeypatch.setattr(ask_ai, "ask_status", lambda: dict(st))
    e = err(client.post("/api/ask", json={"question": "hi"}), 404, "ask_not_configured")
    assert "ANTHROPIC_API_KEY" in e["hint"]
    st["configured"] = True
    out = {"answer": "42", "tools_called": [{"name": "query_metrics", "args": {"metrics": ["sales"]}, "error": False, "truncated": False}],
           "steps": 2, "model": "m", "stopped": "end_turn", "truncated": False, "usage": {"input_tokens": 1}, "latency_s": 0.1}
    monkeypatch.setattr(ask_ai, "ask", lambda q: out)
    d = ok(client.post("/api/ask", json={"question": "what is sales?"}))["data"]
    assert d["answer"] == "42" and d["tools_called"][0]["name"] == "query_metrics" and d["status"]["configured"] is True

    def limit(q):
        raise ask_ai.AskLimitReached("Daily limit of 5 questions reached")
    monkeypatch.setattr(ask_ai, "ask", limit)
    err(client.post("/api/ask", json={"question": "x"}), 429, "ask_limit_reached")
    err(client.post("/api/ask", json={"question": ""}), 400, "invalid_input")
    err(client.post("/api/ask", json={"question": "x" * 3000}), 400, "invalid_input")
    err(client.post("/api/ask", json={}), 400, "invalid_input")


def test_every_json_response_is_scrubbed_even_if_a_tool_leaks_an_id(client, monkeypatch):
    monkeypatch.setattr(analysis, "get_trend", lambda *a, **k: {"domain": "sales", "metric": "sales", "grain": "week", "range": {},
                        "dimension": None, "source": f"id {LONG}", "series": [], "summary": {}, "metrics": [{}], "notes": [LONG]})
    r = client.get("/api/trends?metric=sales&grain=week&start=2020-01-01&end=2020-02-01")
    assert r.status_code == 200 and not HEX64.search(r.text) and LONG[:8] in r.text
