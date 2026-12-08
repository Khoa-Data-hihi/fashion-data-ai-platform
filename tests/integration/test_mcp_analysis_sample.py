"""Analysis tools and metric alerts (get_breakdown, get_trend, compare_periods, analyze_rca, A5/A8/A9) on a built
warehouse, compared with independent SQL on the silver tables. Only aggregates are compared; no rows are printed.

Scenario: the spring-2020 store-closure collapse, 2020-W10 (2020-03-02..08) vs 2020-W14 (2020-03-30..04-05)."""
import math

import duckdb
import pytest
from fdp_mcp import analysis as A
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

KW = {"require_certified": False}
W10 = ("2020-03-02", "2020-03-08")
W14 = ("2020-03-30", "2020-04-05")


@pytest.fixture(scope="module")
def ctx():
    c = T.build_context(SETTINGS)
    yield c
    c.db.close()


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(SETTINGS.duckdb_path), read_only=True)
    yield c
    c.close()


def _sales_by(con, rng, group_sql, join=""):
    sql = (f"SELECT {group_sql}, sum(t.price) FROM silver.transactions t {join} "
           "WHERE t.t_dat BETWEEN ? AND ? GROUP BY 1")
    return dict(con.execute(sql, list(rng)).fetchall())


def _independent_contributions(con, group_sql, join=""):
    a, b = _sales_by(con, W10, group_sql, join), _sales_by(con, W14, group_sql, join)
    keys = set(a) | set(b)
    total = sum(b.get(k, 0) for k in keys) - sum(a.get(k, 0) for k in keys)
    return {k: (b.get(k, 0) - a.get(k, 0)) / total for k in keys}, total


# ------------------------------------------------------------------------------------------ analyze_rca
def test_rca_sales_w10_vs_w14_contributions_sum_to_total_change(ctx, con):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    total = r["total_change"]
    expected = sum(v for v in _sales_by(con, W14, "1").values()) - sum(v for v in _sales_by(con, W10, "1").values())
    assert total["abs"] == pytest.approx(expected, rel=1e-6, abs=1e-6) and total["abs"] < 0
    assert {b["dimension"] for b in r["branches"]} == {"sales_channel", "index_group", "garment_group", "age_band"}
    for b in r["branches"]:
        assert b["exact"] and b["sum_contributions"] == pytest.approx(1.0, abs=1e-6) and abs(b["residual"]) < 1e-6
        assert b["explains_top3_pct"] >= b["explains_pct"] - 1e-9 or b["explains_pct"] > 100
    by = {b["dimension"]: b for b in r["branches"]}
    assert by["sales_channel"]["top_drivers"][0]["value"] == "Store"             # the closure is a Store collapse
    assert by["sales_channel"]["explains_pct"] > 100                             # online grew: the other side is negative
    assert any("BR05" in c for c in r["caveats"]) and r["data_through"] == "2020-09-22"


def test_rca_channel_and_index_group_match_independent_sql_on_silver(ctx, con):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    by = {b["dimension"]: b for b in r["branches"]}
    for dim, group_sql, join in (("sales_channel", "t.sales_channel", ""),
                                 ("index_group", "COALESCE(a.index_group_name, '(unknown)')",
                                  "LEFT JOIN silver.articles a ON a.article_id = t.article_id")):
        expected, _ = _independent_contributions(con, group_sql, join)
        got = {d["value"]: d["explains_pct"] / 100 for d in by[dim]["top_drivers"]}
        assert got                                                               # top-5 of the dimension
        for k, v in got.items():
            assert v == pytest.approx(expected[k], abs=6e-5), (dim, k)           # tool rounds to 2 decimals of a percent
        top_expected = max(expected, key=lambda k: abs(expected[k]))
        assert by[dim]["top_drivers"][0]["value"] == top_expected


def test_rca_kpi_split_sums_to_delta_sales_and_matches_silver_drivers(ctx, con):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    k = r["kpi_split"]
    assert k["applicable"] and {d["driver"] for d in k["drivers"]} == {
        "active_customers", "visits_per_customer", "items_per_visit", "avg_item_price"}
    assert k["sum_contributions"] == pytest.approx(r["total_change"]["abs"], rel=1e-6, abs=1e-6)
    assert abs(k["residual"]) < 1e-6
    assert all(d["contribution"] < 0 for d in k["drivers"])                      # every driver fell
    # independent drivers straight from silver: customers, visits (customer x day x channel), units, sales
    def drivers(rng):
        sales, units, cust = con.execute(
            "SELECT sum(price), count(*), count(DISTINCT customer_id) FROM silver.transactions WHERE t_dat BETWEEN ? AND ?",
            list(rng)).fetchone()
        visits = con.execute(
            "SELECT count(*) FROM (SELECT DISTINCT customer_id, t_dat, sales_channel FROM silver.transactions "
            "WHERE t_dat BETWEEN ? AND ?)", list(rng)).fetchone()[0]
        return {"active_customers": cust, "visits_per_customer": visits / cust, "items_per_visit": units / visits,
                "avg_item_price": sales / units}, sales
    d0, s0 = drivers(W10)
    d1, s1 = drivers(W14)
    s_big = (s1 - s0) / math.log(s1 / s0)
    for d in k["drivers"]:
        expected = s_big * math.log(d1[d["driver"]] / d0[d["driver"]])
        assert d["contribution"] == pytest.approx(expected, rel=1e-5, abs=1e-6), d["driver"]


def test_rca_drilldown_stops_on_channel_store(ctx):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    assert r["drilldown"][0]["dimension"] == "sales_channel" and r["drilldown"][0]["top_drivers"][0]["value"] == "Store"
    assert "80%" in r["stopped_because"] and "sales_channel=Store" in r["stopped_because"]
    # a deeper drill when the first branch is not dominant: restrict to units by dims of a different tree order
    r2 = A.analyze_rca("units", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    assert r2["total_change"]["abs"] < 0 and r2["branches"]


def test_rca_online_share_mix_vs_rate_sums_exactly_and_matches_silver(ctx, con):
    r = A.analyze_rca("online_share", "week", "2020-W11", "2020-W12", ctx=ctx, **KW)
    assert r["total_change"]["abs"] > 0.05                                       # the closure pushes the share up
    for b in r["branches"]:
        assert b["kind"] == "mix_vs_rate" and abs(b["residual"]) < 1e-7
        assert b["rate_effect_total"] + b["mix_effect_total"] == pytest.approx(b["delta_ratio"], abs=1e-7)
    def share(rng):
        on, tot = con.execute("SELECT sum(CASE WHEN sales_channel = 'Online' THEN price END), sum(price) "
                              "FROM silver.transactions WHERE t_dat BETWEEN ? AND ?", list(rng)).fetchone()
        return on / tot
    delta = share(("2020-03-16", "2020-03-22")) - share(("2020-03-09", "2020-03-15"))
    assert r["total_change"]["abs"] == pytest.approx(delta, rel=1e-6)
    assert "kpi_split" in r and r["kpi_split"]["applicable"] is False            # store+online do not multiply to the share


def test_rca_non_additive_dimension_is_skipped_for_ratio_with_visit_denominator(ctx):
    r = A.analyze_rca("items_per_visit", "week", "2020-W10", "2020-W14", dims=["index_group", "sales_channel"],
                      ctx=ctx, **KW)
    assert any(s["dimension"] == "index_group" for s in r.get("skipped_dimensions", []))   # visits are not additive here


# ------------------------------------------------------------------------------------------ breakdown, trend, compare
def test_breakdown_two_dimensions_matches_silver(ctx, con):
    r = A.get_breakdown("sales", "week", "2020-W14", ["sales_channel", "index_group"], ctx=ctx, **KW)
    assert r["source"].startswith("daily mart") and not r["truncated"]
    expected = {(c, i): s for c, i, s in con.execute(
        "SELECT t.sales_channel, COALESCE(a.index_group_name, '(unknown)'), sum(t.price) FROM silver.transactions t "
        "LEFT JOIN silver.articles a ON a.article_id = t.article_id WHERE t.t_dat BETWEEN ? AND ? GROUP BY 1, 2",
        list(W14)).fetchall()}
    got = {(d["values"]["sales_channel"], d["values"]["index_group"]): d["value"] for d in r["data"]}
    assert set(got) == set(expected)
    for k, v in expected.items():
        assert got[k] == pytest.approx(v, abs=5e-8 + 1e-6 * abs(v))
    assert r["total"] == pytest.approx(sum(expected.values()), rel=1e-6)
    assert sum(d["share_pct"] for d in r["data"]) == pytest.approx(100.0, abs=0.3)
    with pytest.raises(T.FdpError, match="non_additive"):
        A.get_breakdown("active_customers", "week", "2020-W14", ["sales_channel", "age_band"], ctx=ctx, **KW)
    one = A.get_breakdown("active_customers", "week", "2020-W14", ["sales_channel"], ctx=ctx, **KW)
    assert one["source"].startswith("period mart") and "share_pct" not in one["data"][0]


def test_trend_sales_weekly_and_non_additive_via_period_mart(ctx):
    r = A.get_trend("sales", "week", "2020-03-02", "2020-04-05", ctx=ctx, **KW)
    assert [p["period"] for p in r["series"]] == [f"2020-W{w}" for w in range(10, 15)]
    s = r["summary"]["(All)"]
    assert s["largest_change"]["from"] == "2020-W11" and s["largest_change"]["to"] == "2020-W12"
    assert s["largest_change"]["pct_change"] < -30 and s["max"]["period"] == "2020-W11"
    via_period = T.query_metrics(["sales"], "week", [p["period"] for p in r["series"]], ctx=ctx, **KW)["data"]
    for p, q in zip(r["series"], sorted(via_period, key=lambda x: x["period"]), strict=True):
        assert p["value"] == pytest.approx(q["metrics"]["sales"], rel=1e-6)
    ac = A.get_trend("active_customers", "week", "2020-03-02", "2020-04-05", ctx=ctx, **KW)
    assert ac["source"].startswith("period mart") and len(ac["series"]) == 5
    with pytest.raises(T.FdpError, match="grain='week' or 'month'"):
        A.get_trend("visits", "day", "2020-03-02", "2020-04-05", ctx=ctx, **KW)
    by_ch = A.get_trend("sales", "week", "2020-03-02", "2020-04-05", "sales_channel", ctx=ctx, **KW)
    assert set(by_ch["summary"]) == {"Store", "Online"}


def test_compare_periods_ranked_by_contribution(ctx):
    r = A.compare_periods("sales", "week", "2020-W10", "2020-W14", "sales_channel", ctx=ctx, **KW)
    assert r["ranked_by_contribution"] and r["data"][0]["value"] == "Store" and r["data"][0]["abs_change"] < 0
    assert sum(d["contribution_pct"] for d in r["data"]) == pytest.approx(100.0, abs=0.02)
    assert r["total"]["abs_change"] == pytest.approx(sum(d["abs_change"] for d in r["data"]), abs=1e-6)
    tot = A.compare_periods("active_customers", "week", "2020-W10", "2020-W14", "sales_channel", ctx=ctx, **KW)
    assert not tot["ranked_by_contribution"] and "contribution_pct" not in tot["data"][0]
    share = A.compare_periods("online_share", "week", "2020-W10", "2020-W14", ctx=ctx, **KW)
    assert share["data"][0]["p2"] > share["data"][0]["p1"]


def test_get_question_tree_sales(ctx):
    t = A.get_question_tree("why_sales_changed", ctx=ctx)
    assert t["root_metric"] == "sales" and len(t["decompose"]) == 4 and t["branches"][0]["by"] == "sales_channel"
    assert {x for x in ctx.registry.trees} >= {"why_sales_changed", "why_online_share_changed"}


# ------------------------------------------------------------------------------------------ alerts, the demo scan
def test_alerts_as_of_2020_04_05_surface_the_store_closure(ctx):
    out = T.list_alerts("2020-04-05", ctx=ctx, **KW)
    assert out["as_of_date"] == "2020-04-05" and out["lookback_weeks"] == 8
    for rule in ("A1", "A5", "A8", "A9"):
        assert out["rules"][rule]["status"] == "ok", rule
    a5 = [a for a in out["alerts"] if a["rule"] == "A5"]
    a9 = [a for a in out["alerts"] if a["rule"] == "A9"]
    sales = next(a for a in a5 if a["evidence"]["metric"] == "sales" and a["evidence"]["domain"] == "sales")   # product also has a sales metric
    assert sales["evidence"]["period"] == "2020-W12" and sales["evidence"]["prev_period"] == "2020-W11"
    assert sales["evidence"]["change_pct"] <= -30 and "sales_channel=Store" in sales["cause"]
    assert set(sales) == {"id", "rule", "severity", "title", "evidence", "cause", "action"}
    assert any(a["evidence"]["period"] == "2020-W12" and a["evidence"]["change_pp"] > 5 for a in a9)
    assert all("BR05" in a["cause"] or "BR05" in a["action"] for a in a9)
    assert all(a["evidence"]["as_of_date"] == "2020-04-05" for a in a5 + a9)
    assert not any(a["evidence"]["period"] > "2020-W14" for a in a5 + a9)         # nothing after the as_of week
    assert [m for m in out["rules"]["A5"]["metrics_scanned"] if m.startswith("sales.")] == ["sales.sales", "sales.units", "sales.visits", "sales.active_customers"]


def test_alerts_before_the_collapse_are_quiet_and_as_of_is_deterministic(ctx):
    calm = T.list_alerts("2020-03-15", ctx=ctx, **KW)
    assert [a for a in calm["alerts"] if a["rule"] in ("A5", "A9")] == []
    assert T.list_alerts("2020-04-05", ctx=ctx, **KW)["alerts"] == T.list_alerts("2020-04-05", ctx=ctx, **KW)["alerts"]
    default = T.list_alerts(ctx=ctx, **KW)
    assert default["as_of_date"] == default["data_as_of_date"] == "2020-09-22"
    with pytest.raises(T.FdpError, match="ISO date"):
        T.list_alerts("yesterday", ctx=ctx)
