"""get_breakdown / get_trend / compare_periods / analyze_rca / get_question_tree and the A5/A8/A9 alert rules on a tiny
synthetic two-week warehouse with the demo spec (hand-computed numbers; no H&M rows)."""
import copy
import datetime as dt
import functools
import types

import duckdb
import pytest
from conftest import FAKE_MANIFEST_NODES, FAKE_RULES
from fdp_mcp import alerts as AL
from fdp_mcp import analysis as _A
from fdp_mcp import tools as T
from fdp_mcp.db import Database
from fdp_mcp.definitions import Manifest
from fdp_mcp.env import Settings
from fdp_mcp.registry import QuestionTree, Registry
from fdp_mcp.sql_builders import (
    QueryError,
    additive_across,
    build_daily_totals_query,
    daily_parts,
)

A = types.SimpleNamespace(                       # the demo spec is domain 'demo' (the tools default to 'sales')
    **{n: functools.partial(getattr(_A, n), domain="demo") for n in ("get_breakdown", "get_trend", "compare_periods", "analyze_rca")},
    get_question_tree=_A.get_question_tree)

# W10 = 2020-03-02..08 (one daily row per channel x index on Mar 2), W11 = 2020-03-09..15 (on Mar 9)
# (channel, index, sales, units)
W10 = [("Store", "Ladies", 40, 20), ("Store", "Men", 20, 10), ("Online", "Ladies", 20, 10), ("Online", "Men", 20, 10)]
W11 = [("Store", "Ladies", 10, 4), ("Store", "Men", 10, 4), ("Online", "Ladies", 25, 10), ("Online", "Men", 25, 10)]
VISITS = {("w10", "(All)"): 30, ("w11", "(All)"): 28, ("w10", "Store"): 20, ("w11", "Store"): 14,
          ("w10", "Online"): 15, ("w11", "Online"): 16}


def _period_rows(week, label, sort, start, end, rows):
    head = ("week", label, sort, start, end, False, dt.date(2020, 3, 15))
    out = []

    def agg(sel):
        s = sum(r[2] for r in rows if sel(r))
        u = sum(r[3] for r in rows if sel(r))
        o = sum(r[2] for r in rows if sel(r) and r[0] == "Online")
        return s, u, o

    s, u, o = agg(lambda r: True)
    out.append((*head, "(All)", "(All)", "(All)", "(All)", s, u, VISITS[(week, "(All)")], o))
    for ch in ("Store", "Online"):
        s, u, o = agg(lambda r, ch=ch: r[0] == ch)
        out.append((*head, "sales_channel", ch, "(All)", "(All)", s, u, VISITS[(week, ch)], o))
    for ix in ("Ladies", "Men"):
        s, u, o = agg(lambda r, ix=ix: r[1] == ix)
        out.append((*head, "index_group", "(All)", ix, "(All)", s, u, 99, o))       # visits across index: non-additive
    return out


@pytest.fixture
def two_weeks(tmp_path, spec):
    path = tmp_path / "two_weeks.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA gold")
    con.execute("""CREATE TABLE gold.mart_demo_metrics_period (period_type VARCHAR, period_label VARCHAR,
        period_sort INTEGER, period_start DATE, period_end DATE, is_partial BOOLEAN, data_through DATE,
        breakdown VARCHAR, sales_channel VARCHAR, index_group VARCHAR, product_group VARCHAR,
        sales DOUBLE, units BIGINT, visits BIGINT, online_sales DOUBLE)""")
    rows = (_period_rows("w10", "2020-W10", 202010, dt.date(2020, 3, 2), dt.date(2020, 3, 8), W10)
            + _period_rows("w11", "2020-W11", 202011, dt.date(2020, 3, 9), dt.date(2020, 3, 15), W11))
    con.executemany(f"INSERT INTO gold.mart_demo_metrics_period VALUES ({', '.join('?' * 15)})", rows)
    con.execute("""CREATE TABLE gold.mart_demo_metrics_daily (date_day DATE, sales_channel VARCHAR, index_group VARCHAR,
        sales DOUBLE, units BIGINT, lines BIGINT)""")
    for day, data in ((dt.date(2020, 3, 2), W10), (dt.date(2020, 3, 9), W11)):
        con.executemany("INSERT INTO gold.mart_demo_metrics_daily VALUES (?, ?, ?, ?, ?, ?)",
                        [(day, c, i, s, u, u) for c, i, s, u in data])
    con.execute("""CREATE TABLE gold.mart_demo_period AS SELECT period_type, period_label, period_sort, period_start,
        period_end, is_partial, data_through FROM gold.mart_demo_metrics_period WHERE breakdown = '(All)'""")
    con.execute("""CREATE TABLE gold.mart_demo_data_status AS SELECT 'transactions' AS source,
        DATE '2020-03-15' AS latest_at, 8::BIGINT AS row_count, DATE '2020-03-15' AS as_of_date""")
    con.close()
    settings = Settings(repo_root=tmp_path, target="sample", duckdb_path=path, max_rows=300, require_certified=True)
    trees = {"why_sales_changed": QuestionTree(
        "why_sales_changed", "Why did sales change?", "sales", decompose=["units", "avg_item_price"],
        branches=[{"by": "sales_channel", "question": "q1"}, {"by": "index_group", "question": "q2"}],
        stop_when="80% or depth 3"),
        "broken": QuestionTree("broken", "x", "nope", branches=[{"by": "colour"}])}
    reg = Registry(specs={"demo": spec}, rules=dict(FAKE_RULES), trees=trees)
    return T.Context(settings, reg, Database(path, 300, 5), Manifest.from_nodes(copy.deepcopy(FAKE_MANIFEST_NODES)))


KW = {"require_certified": False}


# ------------------------------------------------------------------------------------------ builders (pure)
def test_additive_across_rules(spec):
    m = spec.metrics
    assert additive_across(spec, m["sales"], "index_group") and additive_across(spec, m["avg_item_price"], "sales_channel")
    assert additive_across(spec, m["online_share"], "index_group")
    assert not additive_across(spec, m["visits"], "sales_channel")             # non_additive, nothing declared
    m["visits"].additive_across = ["sales_channel"]
    assert additive_across(spec, m["visits"], "sales_channel") and not additive_across(spec, m["visits"], "index_group")


def test_daily_totals_query_shape_and_bound_parameters(spec):
    sql, params = build_daily_totals_query(spec, ["sales", "avg_item_price"], "2020-03-02", "2020-03-08",
                                           ["sales_channel", "index_group"], {"channel": ["Store"]}, require_certified=True)
    assert 'SUM("sales") AS "sales"' in sql and 'SUM("units") AS "units"' in sql
    assert 'GROUP BY 1, 2' in sql and '"sales_channel" IN (?)' in sql and "Store" not in sql
    assert params == [dt.date(2020, 3, 2), dt.date(2020, 3, 8), "Store"]


def test_daily_totals_query_no_group_has_no_group_by(spec):
    sql, params = build_daily_totals_query(spec, ["sales"], "2020-03-02", "2020-03-08")
    assert "GROUP BY" not in sql and len(params) == 2


def test_daily_totals_injection_is_bound_or_rejected(spec):
    sql, _ = build_daily_totals_query(spec, ["sales"], "2020-03-02", "2020-03-08", ["sales_channel"],
                                           {"sales_channel": ["Store"]})
    with pytest.raises(QueryError, match="Unknown value"):                      # value outside the declared list
        build_daily_totals_query(spec, ["sales"], "2020-03-02", "2020-03-08", None, {"sales_channel": ["x' OR '1'='1"]})
    with pytest.raises(QueryError, match="Unknown dimension"):
        build_daily_totals_query(spec, ["sales"], "2020-03-02", "2020-03-08", ['sales_channel"; DROP TABLE x; --'])
    with pytest.raises(QueryError, match="Unknown metric"):
        build_daily_totals_query(spec, ["sales; DROP TABLE x"], "2020-03-02", "2020-03-08")
    with pytest.raises(QueryError, match="ISO date"):
        build_daily_totals_query(spec, ["sales"], "2020-03-02' OR 1=1 --", "2020-03-08")
    with pytest.raises(QueryError, match="after end_date"):
        build_daily_totals_query(spec, ["sales"], "2020-03-09", "2020-03-08")
    assert "DROP" not in sql


def test_daily_parts_refusals_are_actionable(spec):
    with pytest.raises(QueryError, match="non_additive.*ONE dimension"):
        daily_parts(spec, spec.metrics["visits"])
    with pytest.raises(QueryError, match="no daily column"):
        daily_parts(spec, spec.metrics["online_share"])                          # online_sales has no daily column
    assert [p.id for p in daily_parts(spec, spec.metrics["avg_item_price"])] == ["sales", "units"]


# ------------------------------------------------------------------------------------------ get_breakdown
def test_breakdown_one_dimension_uses_period_mart_with_shares(two_weeks):
    r = A.get_breakdown("sales", "week", "2020-W10", ["sales_channel"], ctx=two_weeks)
    assert r["source"].startswith("period mart") and r["total"] == 100
    assert [(d["values"]["sales_channel"], d["value"], d["share_pct"]) for d in r["data"]] == [
        ("Store", 60.0, 60.0), ("Online", 40.0, 40.0)]


def test_breakdown_two_dimensions_uses_daily_mart(two_weeks):
    r = A.get_breakdown("sales", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks)
    assert r["source"].startswith("daily mart") and r["total"] == 100 and r["row_count"] == 4
    top = r["data"][0]
    assert top["values"] == {"sales_channel": "Store", "index_group": "Ladies"} and top["value"] == 40 and top["share_pct"] == 40.0
    assert sum(d["value"] for d in r["data"]) == pytest.approx(100)


def test_breakdown_ratio_recomputed_from_summed_parts_never_averaged(two_weeks):
    r = A.get_breakdown("avg_item_price", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks)
    by = {tuple(d["values"].values()): d["value"] for d in r["data"]}
    assert by[("Store", "Ladies")] == pytest.approx(2.0) and r["total"] == pytest.approx(2.0)   # 100 / 50
    r11 = A.get_breakdown("avg_item_price", "week", "2020-W11", ["sales_channel", "index_group"], ctx=two_weeks)
    assert r11["total"] == pytest.approx(70 / 28)                               # not the mean of the four ratios
    assert "share_pct" not in r11["data"][0]


def test_breakdown_refuses_non_additive_and_channel_ratios_with_advice(two_weeks):
    with pytest.raises(T.FdpError, match="non_additive.*ONE dimension"):
        A.get_breakdown("visits", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks, **KW)
    with pytest.raises(T.FdpError, match="no daily column"):
        A.get_breakdown("online_share", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks, **KW)
    with pytest.raises(T.FdpError, match="not in the daily mart"):
        A.get_breakdown("sales", "week", "2020-W10", ["sales_channel", "product_group"], ctx=two_weeks)
    v = A.get_breakdown("visits", "week", "2020-W10", ["sales_channel"], ctx=two_weeks, **KW)   # one dimension is fine
    assert "share_pct" not in v["data"][0] and v["total"] == 30


def test_breakdown_input_validation(two_weeks):
    with pytest.raises(T.FdpError, match="at least one dimension"):
        A.get_breakdown("sales", "week", "2020-W10", [], ctx=two_weeks)
    with pytest.raises(T.FdpError, match="needs `period`"):
        A.get_breakdown("sales", "week", None, ["sales_channel"], ctx=two_weeks)
    with pytest.raises(T.FdpError, match="Unknown week period"):
        A.get_breakdown("sales", "week", "2031-W01", ["sales_channel"], ctx=two_weeks)
    with pytest.raises(T.FdpError, match="Unknown dimension"):
        A.get_breakdown("sales", "week", "2020-W10", ["region"], ctx=two_weeks)


# ------------------------------------------------------------------------------------------ get_trend
def test_trend_additive_weekly_from_daily_mart_with_summary(two_weeks):
    r = A.get_trend("sales", "week", "2020-03-02", "2020-03-15", ctx=two_weeks)
    assert [(p["period"], p["value"]) for p in r["series"]] == [("2020-W10", 100.0), ("2020-W11", 70.0)]
    s = r["summary"]["(All)"]
    assert s["min"]["value"] == 70 and s["max"]["value"] == 100 and s["last"]["period"] == "2020-W11"
    assert s["largest_change"]["change"] == -30 and s["largest_change"]["pct_change"] == -30.0


def test_trend_with_dimension_and_partial_edge_bucket_flag(two_weeks):
    r = A.get_trend("sales", "week", "2020-03-02", "2020-03-11", "sales_channel", ctx=two_weeks)
    assert {p["group"] for p in r["series"]} == {"Store", "Online"}
    assert [p["partial_bucket"] for p in r["series"] if p["period"] == "2020-W10"] == [False, False]
    assert all(p["partial_bucket"] for p in r["series"] if p["period"] == "2020-W11")   # range ends mid-week


def test_trend_ratio_from_summed_parts(two_weeks):
    r = A.get_trend("avg_item_price", "week", "2020-03-02", "2020-03-15", ctx=two_weeks)
    assert [round(p["value"], 6) for p in r["series"]] == [2.0, 2.5]


def test_trend_non_additive_uses_period_mart_and_refuses_day_grain(two_weeks):
    r = A.get_trend("visits", "week", "2020-03-02", "2020-03-15", ctx=two_weeks, **KW)
    assert r["source"].startswith("period mart") and [p["value"] for p in r["series"]] == [30.0, 28.0]
    with pytest.raises(T.FdpError, match="grain='week' or 'month'"):
        A.get_trend("visits", "day", "2020-03-02", "2020-03-15", ctx=two_weeks, **KW)
    with pytest.raises(T.FdpError, match="Unknown grain"):
        A.get_trend("sales", "year", "2020-03-02", "2020-03-15", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="after end"):
        A.get_trend("sales", "week", "2020-03-15", "2020-03-02", ctx=two_weeks)


def test_trend_dimension_validation(two_weeks):
    with pytest.raises(T.FdpError, match="Unknown dimension"):
        A.get_trend("sales", "week", "2020-03-02", "2020-03-15", "region", ctx=two_weeks)
    pg = A.get_trend("visits", "week", "2020-03-02", "2020-03-15", "sales_channel", ctx=two_weeks, **KW)
    assert {p["group"] for p in pg["series"]} == {"Store", "Online"}            # period mart, one dimension


# ------------------------------------------------------------------------------------------ compare_periods
def test_compare_periods_additive_ranked_by_contribution(two_weeks):
    r = A.compare_periods("sales", "week", "2020-W10", "2020-W11", "sales_channel", ctx=two_weeks)
    assert r["total"] == {"p1": 100.0, "p2": 70.0, "abs_change": -30.0, "pct_change": -30.0}
    assert r["ranked_by_contribution"] is True
    store, online = r["data"]
    assert store["value"] == "Store" and store["abs_change"] == -40 and store["contribution_pct"] == pytest.approx(133.33)
    assert online["value"] == "Online" and online["abs_change"] == 10 and online["contribution_pct"] == pytest.approx(-33.33)
    assert sum(d["contribution_pct"] for d in r["data"]) == pytest.approx(100.0, abs=0.01)
    assert [d["rank"] for d in r["data"]] == [1, 2]


def test_compare_periods_total_ratio_and_non_additive(two_weeks):
    r = A.compare_periods("avg_item_price", "week", "2020-W10", "2020-W11", ctx=two_weeks)
    assert r["data"][0]["p1"] == 2.0 and r["data"][0]["p2"] == 2.5 and r["data"][0]["pct_change"] == 25.0
    n = A.compare_periods("visits", "week", "2020-W10", "2020-W11", "sales_channel", ctx=two_weeks, **KW)
    assert n["ranked_by_contribution"] is False and all("contribution_pct" not in d for d in n["data"])
    assert n["data"][0]["value"] == "Store" and n["data"][0]["abs_change"] == -6
    with pytest.raises(T.FdpError, match="same period"):
        A.compare_periods("sales", "week", "2020-W10", "2020-w10", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="Unknown or unsupported period_type"):
        A.compare_periods("sales", "ltd", "LTD", "LTD", ctx=two_weeks)


# ------------------------------------------------------------------------------------------ analyze_rca
def test_rca_additive_contributions_kpi_split_and_drilldown(two_weeks):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W11", ctx=two_weeks)
    assert r["total_change"] == {"p1": 100.0, "p2": 70.0, "abs": -30.0, "pct": -30.0}
    ch = next(b for b in r["branches"] if b["dimension"] == "sales_channel")
    assert ch["top_drivers"][0]["value"] == "Store" and ch["explains_pct"] == pytest.approx(133.33)
    assert ch["sum_contributions"] == pytest.approx(1.0) and ch["residual"] == pytest.approx(0.0, abs=1e-9)
    ix = next(b for b in r["branches"] if b["dimension"] == "index_group")
    assert ix["top_drivers"][0]["value"] == "Ladies" and ix["explains_pct"] == pytest.approx(83.33)   # -25 of -30
    k = r["kpi_split"]                                                           # sales = units x avg_item_price
    assert k["applicable"] and k["sum_contributions"] == pytest.approx(-30.0) and abs(k["residual"]) < 1e-9
    assert {d["driver"] for d in k["drivers"]} == {"units", "avg_item_price"}
    assert r["drilldown"][0]["dimension"] == "sales_channel" and r["drilldown"][0]["scope_change"] == -30
    assert "sales_channel=Store" in r["stopped_because"]
    assert any("BR05" in c for c in r["caveats"]) and r["data_through"] == "2020-03-15"


def test_rca_dims_argument_and_unknown_tree_and_period_errors(two_weeks):
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W11", dims=["index_group"], ctx=two_weeks)
    assert [b["dimension"] for b in r["branches"]] == ["index_group"]
    with pytest.raises(T.FdpError, match="Unknown question tree"):
        A.analyze_rca("sales", "week", "2020-W10", "2020-W11", tree="nope", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="is about"):
        A.analyze_rca("units", "week", "2020-W10", "2020-W11", tree="why_sales_changed", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="same period"):
        A.analyze_rca("sales", "week", "2020-W10", "2020-W10", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="Unknown week period"):
        A.analyze_rca("sales", "week", "2020-W10", "2020-W40", ctx=two_weeks)


def test_rca_ratio_mix_vs_rate_and_skipped_dimensions(two_weeks):
    r = A.analyze_rca("avg_item_price", "week", "2020-W10", "2020-W11", dims=["sales_channel", "index_group"], ctx=two_weeks)
    assert r["total_change"]["abs"] == pytest.approx(0.5)
    for b in r["branches"]:
        assert b["kind"] == "mix_vs_rate" and abs(b["residual"]) < 1e-9
        assert b["rate_effect_total"] + b["mix_effect_total"] == pytest.approx(0.5, abs=1e-6)
    assert "no question tree" in r["stopped_because"]
    # items_per_visit would be units/visits: not in the demo spec; visits (non-additive) as a ratio denominator is skipped
    r2 = A.analyze_rca("online_share", "week", "2020-W10", "2020-W11", dims=["sales_channel"], ctx=two_weeks, **KW)
    assert r2["branches"][0]["kind"] == "mix_vs_rate" and r2["total_change"]["change_points"] == pytest.approx(31.43, abs=0.01)


def test_rca_non_additive_metric_flags_overlap(two_weeks):
    r = A.analyze_rca("visits", "week", "2020-W10", "2020-W11", dims=["sales_channel"], ctx=two_weeks, **KW)
    b = r["branches"][0]
    assert b["exact"] is False and "not additive" in b["note"]
    assert b["residual"] != 0                                                    # (-2) vs the segments (-6 + 1 = -5)
    assert "no question tree" in r["stopped_because"]


def test_rca_kpi_split_refused_for_non_positive_driver(two_weeks):
    two_weeks.db.close()
    con = duckdb.connect(str(two_weeks.settings.duckdb_path))
    con.execute("UPDATE gold.mart_demo_metrics_period SET units = 0 WHERE period_label = '2020-W11' AND breakdown = '(All)'")
    con.close()
    r = A.analyze_rca("sales", "week", "2020-W10", "2020-W11", ctx=two_weeks)
    assert r["kpi_split"]["applicable"] is False
    assert "undefined" in r["kpi_split"]["reason"]


def test_rca_refused_under_a_data_scope(two_weeks):
    from fdp_mcp.scope import request_scope
    with request_scope({"sales_channel": ["Store"]}), pytest.raises(T.FdpError, match="scope"):
        A.analyze_rca("sales", "week", "2020-W10", "2020-W11", ctx=two_weeks)


def test_certified_gate_applies_to_new_tools(two_weeks):
    for fn, args in ((A.get_breakdown, ("visits", "week", "2020-W10", ["sales_channel"])),
                     (A.compare_periods, ("visits", "week", "2020-W10", "2020-W11")),
                     (A.analyze_rca, ("visits", "week", "2020-W10", "2020-W11")),
                     (A.get_trend, ("visits", "week", "2020-03-02", "2020-03-15"))):
        with pytest.raises(T.FdpError, match="certified"):
            fn(*args, ctx=two_weeks)


# ------------------------------------------------------------------------------------------ question tree
def test_get_question_tree_valid_unknown_and_invalid(two_weeks):
    t = A.get_question_tree("why_sales_changed", ctx=two_weeks)
    assert t["valid"] and t["root_metric"] == "sales" and [b["by"] for b in t["branches"]] == ["sales_channel", "index_group"]
    with pytest.raises(T.FdpError, match="Available trees"):
        A.get_question_tree("nope", ctx=two_weeks)
    with pytest.raises(T.FdpError, match="invalid"):
        A.get_question_tree("broken", ctx=two_weeks)


# ------------------------------------------------------------------------------------------ alerts: detectors
def test_a5_threshold_edges_exactly_30_and_29_9():
    assert len(AL.detect_wow_drops([("w1", 100), ("w2", 70)])) == 1             # exactly -30%: alert
    assert AL.detect_wow_drops([("w1", 100), ("w2", 70.1)]) == []               # -29.9%: no alert
    assert len(AL.detect_wow_drops([("w1", 10), ("w2", 7)])) == 1               # float edge 3/10
    hit = AL.detect_wow_drops([("w1", 100), ("w2", 50), ("w3", 60)])
    assert hit[0]["period"] == "w2" and hit[0]["change_pct"] == pytest.approx(-50.0)
    assert AL.detect_wow_drops([("w1", 0), ("w2", 0)]) == [] and AL.detect_wow_drops([("w1", None), ("w2", 1)]) == []
    assert AL.detect_wow_drops([("w1", 100), ("w2", 150)]) == []                # rises never alert


def _days(values, start=dt.date(2020, 1, 1)):
    return [(start + dt.timedelta(days=i), float(v)) for i, v in enumerate(values)]


def test_a8_constant_series_no_alert_and_zero_std_handled():
    days = _days([10] * 40)
    assert AL.detect_zscore(days, days[0][0]) == []                              # std = 0 everywhere: undefined z, skipped
    spike = _days([10] * 40 + [99])
    assert AL.detect_zscore(spike, spike[0][0]) == []                            # std 0 and a jump: still no division by zero


def test_a8_flags_spike_with_hand_computed_z_and_requires_14_observations():
    base = [9, 11] * 14                                                          # 28 days, mean 10, sample std sqrt(28/27)
    days = _days([*base, 20])
    hit = AL.detect_zscore(days, days[-1][0])
    assert len(hit) == 1 and hit[0]["z"] == pytest.approx(10 / (28 / 27) ** 0.5) and hit[0]["n"] == 28
    assert hit[0]["date"] == days[-1][0] and hit[0]["mean"] == pytest.approx(10.0)
    short = _days([9, 11] * 6 + [30])                                            # only 12 observations: no verdict
    assert AL.detect_zscore(short, short[0][0]) == []
    ok = _days([9, 11] * 7 + [30])                                               # exactly 14 observations: scored
    assert len(AL.detect_zscore(ok, ok[0][0])) == 1


def test_a8_window_excludes_the_day_itself_and_respects_scan_from_and_both_directions():
    base = [9, 11] * 14
    days = _days([*base, 0])                                                     # a drop to 0 is |z| >= 3 too
    assert AL.detect_zscore(days, days[-1][0])[0]["z"] < -3
    assert AL.detect_zscore(days, days[-1][0] + dt.timedelta(days=1)) == []      # outside the scan window
    below = _days([*base, 12])                                                   # z ~ 1.97: below the limit
    assert AL.detect_zscore(below, below[0][0]) == []


def test_a9_share_shift_threshold_and_direction():
    assert AL.detect_share_shifts([("w1", 0.20), ("w2", 0.26)])[0]["change_pp"] == pytest.approx(6.0)
    assert AL.detect_share_shifts([("w1", 0.20), ("w2", 0.25)]) == []            # exactly 5 pp is not MORE than 5
    assert AL.detect_share_shifts([("w1", 0.30), ("w2", 0.2)])[0]["change_pp"] == pytest.approx(-10.0)
    assert AL.detect_share_shifts([("w1", None), ("w2", 0.9)]) == []


# ------------------------------------------------------------------------------------------ alerts: rules on the DB
def test_rules_a5_a9_on_two_week_db_with_cause_and_shape(two_weeks):
    seen = []

    def rca(domain, metric, ptype, p1, p2):
        seen.append((metric, ptype, p1, p2))
        return _A.analyze_rca(metric, ptype, p1, p2, domain=domain, ctx=two_weeks, **KW)

    out = AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "none.json",
                             as_of="2020-03-15", rca_fn=rca, certified_only=False)
    by_rule = {}
    for a in out["alerts"]:
        by_rule.setdefault(a["rule"], []).append(a)
        assert set(a) == {"id", "rule", "severity", "title", "evidence", "cause", "action"}
    a5 = {a["evidence"]["metric"]: a for a in by_rule["A5"]}
    assert set(a5) == {"sales", "units"}                                         # sales 100 -> 70 is exactly -30%
    assert a5["sales"]["evidence"]["change_pct"] == pytest.approx(-30.0) and a5["units"]["evidence"]["change_pct"] == pytest.approx(-44.0)
    assert "Store" in a5["sales"]["cause"] and a5["sales"]["evidence"]["top_drivers"][0]["value"] == "Store"
    assert "BR05" in a5["sales"]["cause"]
    a9 = by_rule["A9"][0]
    assert a9["evidence"]["change_pp"] == pytest.approx(31.43, abs=0.01) and a9["severity"] == "critical"
    assert "BR05" in a9["cause"] or "BR05" in a9["action"]
    assert ("sales", "week", "2020-W10", "2020-W11") in seen
    assert out["rules"]["A5"]["status"] == "ok" and out["rules"]["A8"]["status"] == "ok" and out["as_of_date"] == "2020-03-15"
    assert "A8" not in by_rule                                                   # a 2-day daily mart has no 14 observations


def test_rules_respect_as_of_and_certified_only(two_weeks):
    early = AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "none.json",
                               as_of="2020-03-14", certified_only=False)           # W11 is not complete yet: no pair to compare
    assert [a for a in early["alerts"] if a["rule"] in ("A5", "A8", "A9")] == []
    strict = AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "none.json",
                                as_of="2020-03-15", certified_only=True)
    assert {a["rule"] for a in strict["alerts"]} >= {"A5"} and "A9" not in {a["rule"] for a in strict["alerts"]}   # online_share is draft
    assert strict["rules"]["A9"]["metrics_scanned"] == []


def test_evaluate_alerts_validates_inputs_and_tool_wraps_errors(two_weeks):
    with pytest.raises(ValueError, match="ISO date"):
        AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "x.json", as_of="soon")
    with pytest.raises(ValueError, match="lookback_weeks"):
        AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "x.json", lookback_weeks=0)
    with pytest.raises(T.FdpError, match="lookback_weeks"):
        T.list_alerts(lookback_weeks=99, ctx=two_weeks)
    out = T.list_alerts("2020-03-15", 8, ctx=two_weeks, require_certified=False)
    assert out["rules"]["A5"]["alerts"] == 2 and out["not_yet_implemented"] == [] and out["rules"]["A10"]["status"] == "no data"


# ------------------------------------------------------------------------------------------ review fixes (regressions)
def _add_w11_segment(ctx, sales, units, *, fix_total):
    """Add a channel 'Outlet' that exists only in 2020-W11 (period mart); optionally keep the '(All)' row consistent."""
    con = duckdb.connect(str(ctx.settings.duckdb_path))
    con.execute("INSERT INTO gold.mart_demo_metrics_period VALUES ('week','2020-W11',202011,DATE '2020-03-09',"
                f"DATE '2020-03-15',false,DATE '2020-03-15','sales_channel','Outlet','(All)','(All)',{sales},{units},5,0)")
    if fix_total:
        con.execute(f"UPDATE gold.mart_demo_metrics_period SET sales = sales + {sales}, units = units + {units} "
                    "WHERE period_label = '2020-W11' AND breakdown = '(All)'")
    con.close()


def test_compare_ratio_contributions_are_mix_rate_and_add_up_to_the_total_change(two_weeks):
    # W10: Store 60/30, Online 40/20 (both 2.0). W11: Store 20/8, Online 50/20 (both 2.5). total 2.0 -> 2.5 (+0.5).
    # weights W10 .6/.4, W11 .2857/.7143: Store rate .3 + mix -.7857 = -.4857; Online rate .2 + mix .7857 = .9857.
    r = A.compare_periods("avg_item_price", "week", "2020-W10", "2020-W11", "sales_channel", ctx=two_weeks)
    assert r["ranked_by_contribution"] is True
    by = {d["value"]: d for d in r["data"]}
    assert by["Store"]["effect"] == pytest.approx(-0.485714, abs=1e-5) and by["Online"]["effect"] == pytest.approx(0.985714, abs=1e-5)
    assert by["Store"]["rate_effect"] == pytest.approx(0.3) and by["Online"]["mix_effect"] == pytest.approx(0.785714, abs=1e-5)
    assert sum(d["effect"] for d in r["data"]) == pytest.approx(r["total"]["abs_change"], abs=1e-6)
    assert sum(d["contribution_pct"] for d in r["data"]) == pytest.approx(100.0, abs=0.05)      # was 200% (abs_change / total)
    assert r["data"][0]["value"] == "Online"                                                    # ranked by |effect|
    assert "do not add up" in " ".join(r["notes"]) and "mix" in " ".join(r["notes"])


def test_compare_ratio_segment_present_only_in_p2_is_entering_not_zero(two_weeks):
    _add_w11_segment(two_weeks, 10, 4, fix_total=True)           # W11 total 80/32 = 2.5; Outlet ratio 2.5, weight .125
    r = A.compare_periods("avg_item_price", "week", "2020-W10", "2020-W11", "sales_channel", ctx=two_weeks)
    by = {d["value"]: d for d in r["data"]}
    assert by["Outlet"]["p1"] is None and by["Outlet"]["p2"] == pytest.approx(2.5)
    assert by["Outlet"]["abs_change"] is None and by["Outlet"]["status"].startswith("entering")
    assert by["Outlet"]["rate_effect"] == 0 and by["Outlet"]["mix_effect"] == pytest.approx(0.3125)
    assert by["Store"]["effect"] == pytest.approx(-0.575) and by["Online"]["effect"] == pytest.approx(0.7625)
    assert sum(d["effect"] for d in r["data"]) == pytest.approx(0.5, abs=1e-6)
    assert sum(d["contribution_pct"] for d in r["data"]) == pytest.approx(100.0, abs=0.05)


def test_compare_ratio_untied_segments_are_flagged(two_weeks):
    _add_w11_segment(two_weeks, 10, 2, fix_total=False)          # segments 80/30 = 2.667 but the total row says 2.5
    r = A.compare_periods("avg_item_price", "week", "2020-W10", "2020-W11", "sales_channel", ctx=two_weeks)
    assert any("do not add up to the total row" in n for n in r["notes"])


def test_breakdown_truncated_flag_when_multi_dimension_query_hits_the_row_cap(two_weeks):
    full = A.get_breakdown("sales", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks)
    assert full["truncated"] is False and full["row_count"] == 4
    two_weeks.db.max_rows = 2
    cut = A.get_breakdown("sales", "week", "2020-W10", ["sales_channel", "index_group"], ctx=two_weeks)
    assert cut["truncated"] is True and cut["row_count"] == 2 and any("truncated" in n for n in cut["notes"])


def _long_daily(ctx):
    """Daily history Feb 1 .. Feb 29 (alternating 90/110 sales) before the fixture's Mar 2 and Mar 9 rows (100 each):
    the data ends on 2020-03-09; Mar 3-8 are days inside the data without rows (= 0)."""
    con = duckdb.connect(str(ctx.settings.duckdb_path))
    for i in range(29):
        con.execute("INSERT INTO gold.mart_demo_metrics_daily VALUES (?, 'Store', 'Ladies', ?, 5, 5)",
                    [dt.date(2020, 2, 1) + dt.timedelta(days=i), 90.0 if i % 2 else 110.0])
    con.close()


def _a8(ctx, as_of):
    return AL.rule_a8(ctx.db, ctx.registry.specs, dt.date.fromisoformat(as_of), 8, None, False)


def test_a8_as_of_after_the_data_is_capped_and_equals_as_of_last_data_day(two_weeks):
    _long_daily(two_weeks)
    at_end, d_end = _a8(two_weeks, "2020-03-09")
    late, d_late = _a8(two_weeks, "2020-04-30")
    def key(a):
        return (a["id"], a["evidence"]["z"], a["evidence"]["value"])
    assert [key(a) for a in late] == [key(a) for a in at_end] and late                  # same result, not empty
    assert all(a["evidence"]["date"] <= "2020-03-09" for a in late)                      # no invented zero days after the data
    assert all(a["evidence"]["series_capped_at_data_end"] is True and a["evidence"]["series_end"] == "2020-03-09" for a in late)
    assert "demo.sales" in d_late["series_capped_at_data_end"]
    assert d_end["series_capped_at_data_end"] == []
    assert any(a["evidence"]["date"] == "2020-03-03" for a in late)                      # a day INSIDE the data with no rows is still 0


def test_a5_and_a9_as_of_after_the_data_equal_as_of_last_data_day(two_weeks):
    specs = two_weeks.registry.specs
    for rule in (AL.rule_a5, AL.rule_a9):
        at_end, _ = rule(two_weeks.db, specs, dt.date(2020, 3, 15), 8, None, False)
        late, _ = rule(two_weeks.db, specs, dt.date(2020, 10, 31), 8, None, False)
        assert at_end and [a["id"] for a in late] == [a["id"] for a in at_end]
        assert [a["evidence"]["change_pct" if rule is AL.rule_a5 else "change_pp"] for a in late] == \
               [a["evidence"]["change_pct" if rule is AL.rule_a5 else "change_pp"] for a in at_end]


def test_alerts_a5_a8_a9_refused_under_a_data_scope_a1_continues(two_weeks):
    from fdp_mcp.scope import request_scope
    with request_scope({"sales_channel": ["Store"]}):
        out = AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "none.json",
                                 as_of="2020-03-15", certified_only=False)
    for rule in ("A5", "A8", "A9"):
        assert out["rules"][rule]["status"] == "refused: data scope active" and out["rules"][rule]["alerts"] == 0
    assert out["rules"]["A1"]["status"] == "ok" and out["rules"]["A10"]["status"] == "no data"
    assert not [a for a in out["alerts"] if a["rule"] in ("A5", "A8", "A9")]
    free = AL.evaluate_alerts(two_weeks.db, two_weeks.registry.specs, two_weeks.settings.repo_root / "none.json",
                              as_of="2020-03-15", certified_only=False)
    assert free["rules"]["A5"]["status"] == "ok"
