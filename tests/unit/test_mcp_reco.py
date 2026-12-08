"""Phase 5 MCP side: recommend_for_customer, get_customer_profile, alert A10 and the no-daily-grain domain (reco).

Synthetic numbers and ids only (no H&M rows). The tiny warehouse below mirrors the reco tables and the gold dims/facts the
tools read."""
from __future__ import annotations

import copy
import datetime as dt

import duckdb
import pytest
from fdp_mcp import alerts as AL
from fdp_mcp import analysis as A
from fdp_mcp import customers as C
from fdp_mcp import registry as R
from fdp_mcp import tools as T
from fdp_mcp.db import Database
from fdp_mcp.env import Settings
from fdp_mcp.registry import Registry, Rule, spec_from_dict
from fdp_mcp.sql_builders import QueryError, build_daily_query, build_period_query, shape_period_rows

CID_A, CID_B, CID_C = "a" * 64, "b" * 64, "c" * 64          # C exists but never purchased
AS_OF = dt.date(2020, 9, 22)

RECO_SPEC = {
    "domain": "reco",
    "tables": {"period": "gold.mart_reco_metrics_period", "periods": "gold.mart_reco_period",
               "status": "gold.mart_reco_data_status"},                       # NO daily table
    "period_notes": "One row per run x model x breakdown.",
    "dimensions": {
        "model": {"column": "model", "label": "Model", "total_value": "(All)", "values": ["popularity", "blend"],
                  "depends_on": ["gold.mart_reco_metrics_period.model"], "in_daily_mart": False},
        "age_band": {"column": "age_band", "label": "Age band", "total_value": "(All)", "values": ["<25", "55+"],
                     "depends_on": ["gold.mart_reco_metrics_period.age_band"], "in_daily_mart": False},
        "activity_level": {"column": "activity_level", "label": "Activity", "total_value": "(All)",
                           "values": ["lapsed", "new"], "depends_on": ["gold.mart_reco_metrics_period.activity_level"],
                           "in_daily_mart": False},
    },
    "metrics": {
        "map_at_12": {"kind": "period_base", "column": "map_at_12", "label": "MAP@12", "unit": "score 0-1",
                      "formula": "mean AP@12", "depends_on": ["gold.mart_reco_metrics_period.map_at_12"],
                      "additivity": "non_additive", "status": "certified", "description": "MAP@12."},
        "lift_vs_popularity_map": {"kind": "period_base", "column": "lift_vs_popularity_map", "label": "Lift",
                                   "unit": "ratio", "formula": "map / popularity map",
                                   "depends_on": ["gold.mart_reco_metrics_period.lift_vs_popularity_map"],
                                   "additivity": "non_additive", "status": "certified", "description": "Lift."},
        "customers_evaluated": {"kind": "period_base", "column": "customers_evaluated", "label": "Customers",
                                "unit": "customers", "formula": "COUNT", "additivity": "non_additive",
                                "depends_on": ["gold.mart_reco_metrics_period.customers_evaluated"],
                                "status": "certified", "description": "Customers."},
    },
}
DBT_PROJECT = """vars:
  as_of_date: '2020-09-22'
  active_window_days: 90
  lapsed_window_days: 180
  preferred_channel_both_min: 0.4
  preferred_channel_both_max: 0.6
"""


def build_reco_db(path, *, blend=0.03, popularity=0.02, with_marts=True, seg_lifts=None):
    """Tiny warehouse: reco.* tables, dims/facts for customers A, B, C, and the reco marts."""
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA gold")
    con.execute("CREATE SCHEMA reco")
    con.execute("CREATE TABLE reco.reco_runs (run_id VARCHAR, kind VARCHAR, as_of_date DATE, cutoff_date DATE, "
                "params_json VARCHAR, created_at TIMESTAMP, code_version VARCHAR)")
    con.execute("INSERT INTO reco.reco_runs VALUES ('serving_2020-09-15','serving',DATE '2020-09-15',DATE '2020-09-15','{}',"
                "TIMESTAMP '2026-01-01 00:00:00','x'), ('serving_2020-09-22','serving',DATE '2020-09-22',"
                "DATE '2020-09-22','{}',TIMESTAMP '2026-01-02 00:00:00','x'), ('eval_x','evaluation',DATE '2020-09-22',"
                "DATE '2020-09-15','{}',TIMESTAMP '2026-01-03 00:00:00','x')")
    con.execute("CREATE TABLE reco.reco_predictions (customer_id VARCHAR, rank INTEGER, article_id VARCHAR, score DOUBLE, "
                "reason VARCHAR, model VARCHAR, as_of_date DATE)")
    rows = []
    for rank in range(1, 13):
        rows.append((CID_A, rank, f"A{rank:02d}", 1.0 / rank, "repurchase" if rank <= 8 else "popularity", "blend", AS_OF))
        rows.append((CID_B, rank, f"B{rank:02d}", 1.0 / rank, "age_band_popularity", "blend", AS_OF))
        rows.append((CID_A, rank, f"P{rank:02d}", 0.5, "popularity", "popularity", AS_OF))          # other model: never served
        rows.append((CID_A, rank, f"O{rank:02d}", 0.5, "popularity", "blend", dt.date(2020, 9, 15)))   # older run: never served
    con.executemany("INSERT INTO reco.reco_predictions VALUES (?,?,?,?,?,?,?)", rows)
    con.execute("CREATE TABLE gold.dim_article (article_id VARCHAR, prod_name VARCHAR, product_type_name VARCHAR, "
                "product_group_name VARCHAR, index_group_name VARCHAR, colour_group_name VARCHAR, department_name VARCHAR)")
    arts = [("A01", "Tee", "T-shirt", "Upper", "Ladieswear", "Black", "Jersey"),
            ("A02", "Chino", "Trousers", "Lower", "Ladieswear", "Blue", "Trousers"),
            ("A03", "Gown", "Dress", "Full", "Menswear", "Black", "Dresses")]
    arts += [(f"{p}{i:02d}", f"n{p}{i}", "t", "g", "i", "c", "d") for p in "ABPO" for i in range(4, 13)]
    con.executemany("INSERT INTO gold.dim_article VALUES (?,?,?,?,?,?,?)", arts)
    con.execute("CREATE TABLE gold.fact_sales_line (customer_id VARCHAR, article_id VARCHAR, price DOUBLE, date_day DATE, "
                "sales_channel VARCHAR)")
    con.executemany("INSERT INTO gold.fact_sales_line VALUES (?,?,?,?,?)", [
        (CID_A, "A01", 0.6, dt.date(2020, 8, 1), "Store"), (CID_A, "A02", 0.4, dt.date(2020, 8, 1), "Store"),
        (CID_A, "A01", 0.5, dt.date(2020, 9, 1), "Online"), (CID_A, "A03", 0.25, dt.date(2020, 9, 10), "Store"),
        (CID_B, "A02", 1.0, dt.date(2019, 1, 5), "Online")])
    con.execute("CREATE TABLE gold.fact_visit AS SELECT customer_id, date_day, sales_channel, COUNT(*) AS lines, "
                "SUM(price) AS sales FROM gold.fact_sales_line GROUP BY 1, 2, 3")
    con.execute("CREATE TABLE gold.dim_customer (customer_id VARCHAR, club_member_status VARCHAR, fashion_news_frequency "
                "VARCHAR, age_band VARCHAR, first_purchase_date DATE, last_purchase_date DATE, purchase_line_count BIGINT, "
                "is_new_customer_reportable BOOLEAN)")
    con.executemany("INSERT INTO gold.dim_customer VALUES (?,?,?,?,?,?,?,?)", [
        (CID_A, "ACTIVE", "NONE", "25-34", dt.date(2020, 8, 1), dt.date(2020, 9, 10), 4, True),
        (CID_B, "ACTIVE", "NONE", "55+", dt.date(2019, 1, 5), dt.date(2019, 1, 5), 1, False),
        (CID_C, "PRE-CREATE", "NONE", "<25", None, None, 0, False)])
    mart = ("CREATE TABLE gold.mart_reco_metrics_period (period_type VARCHAR, period_label VARCHAR, period_sort INTEGER, "
            "period_start DATE, period_end DATE, is_partial BOOLEAN, data_through DATE, run_id VARCHAR, model VARCHAR, "
            "breakdown VARCHAR, age_band VARCHAR, activity_level VARCHAR, customers_evaluated BIGINT, map_at_12 DOUBLE, "
            "lift_vs_popularity_map DOUBLE)")
    con.execute(mart)
    con.execute("CREATE TABLE gold.mart_reco_period (period_type VARCHAR, period_label VARCHAR, period_sort INTEGER, "
                "period_start DATE, period_end DATE, is_partial BOOLEAN, data_through DATE, run_id VARCHAR, cutoff_date DATE)")
    con.execute("CREATE TABLE gold.mart_reco_data_status (source VARCHAR, latest_at TIMESTAMP, row_count BIGINT, as_of_date DATE)")
    if with_marts:
        head = "'validation_window','2020-09-16..2020-09-22',20200922,DATE '2020-09-16',DATE '2020-09-22',false,DATE '2020-09-22','eval_x'"
        lifts = {"<25": 1.2, "55+": 0.5} | (seg_lifts or {})
        rows = [f"({head},'blend','(All)','(All)','(All)',100,{blend},{blend / popularity if popularity else 'NULL'})",
                f"({head},'popularity','(All)','(All)','(All)',100,{popularity},1.0)"]
        for seg, lift in lifts.items():
            rows.append(f"({head},'blend','age_band','{seg}','(All)',50,{0.02 * lift},{lift})")
            rows.append(f"({head},'popularity','age_band','{seg}','(All)',50,0.02,1.0)")
        con.execute("INSERT INTO gold.mart_reco_metrics_period VALUES " + ", ".join(rows))
        con.execute("INSERT INTO gold.mart_reco_period VALUES ('validation_window','2020-09-16..2020-09-22',20200922,"
                    "DATE '2020-09-16',DATE '2020-09-22',false,DATE '2020-09-22','eval_x',DATE '2020-09-15')")
        con.execute("INSERT INTO gold.mart_reco_data_status VALUES ('reco_eval', TIMESTAMP '2026-01-03 00:00:00', 9, DATE '2020-09-22')")
    con.close()
    return path


def make_ctx(tmp_path, *, max_rows=300, dbt=DBT_PROJECT, **db_kw):
    path = build_reco_db(tmp_path / "wh.duckdb", **db_kw)
    (tmp_path / "warehouse" / "dbt").mkdir(parents=True, exist_ok=True)
    (tmp_path / "warehouse" / "dbt" / "dbt_project.yml").write_text(dbt, encoding="utf-8")
    settings = Settings(repo_root=tmp_path, target="sample", duckdb_path=path, max_rows=max_rows, require_certified=True)
    spec = spec_from_dict(copy.deepcopy(RECO_SPEC))
    reg = Registry(specs={"reco": spec}, rules={"BR05": Rule("BR05", "Channel mapping", "1 is Store, 2 is Online.", {},
                                                             used_by=["sales"], confirmed=False, confirm_with="profiling")})
    return T.Context(settings, reg, Database(path, max_rows, 5), None)


def _sub(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    return d


@pytest.fixture
def rctx(tmp_path):
    c = make_ctx(tmp_path)
    yield c
    c.db.close()


@pytest.fixture
def reco_spec():
    return spec_from_dict(copy.deepcopy(RECO_SPEC))


# ------------------------------------------------------------------------------------------ validation
@pytest.mark.parametrize("bad", ["", "   ", None, 42, "a b", "a'; DROP TABLE x;--", "é" * 10, "a" * 65, "abc-def"])
def test_customer_id_validation_rejects(bad):
    with pytest.raises(QueryError, match="customer_id"):
        C.validate_customer_id(bad)


def test_customer_id_validation_accepts_full_hash_and_strips():
    assert C.validate_customer_id(f"  {CID_A}  ") == CID_A
    assert C.validate_customer_id("Ab12") == "Ab12"          # short ids are valid FORMAT; the lookup then says unknown


@pytest.mark.parametrize("k", [0, -1, 13, 100, "5", 5.0, True, None])
def test_k_bounds_rejected(k):
    with pytest.raises(QueryError, match="k must be"):
        C.validate_k(k, 300)


def test_k_bounds_accepted_and_row_cap_lowers_it():
    assert [C.validate_k(k, 300) for k in (1, 7, 12)] == [1, 7, 12]
    assert C.validate_k(12, 5) == 5 and C.validate_k(3, 5) == 3 and C.validate_k(12, 1) == 1


# ------------------------------------------------------------------------------------------ SQL builders and binding
def test_recommendation_query_binds_every_value():
    sql, params = C.build_recommendation_query(CID_A, AS_OF, 7)
    assert params == [CID_A, "blend", AS_OF, 7]
    assert sql.count("?") == 4 and CID_A not in sql and "blend" not in sql
    assert "reco.reco_predictions" in sql and "gold.dim_article" in sql and "ORDER BY p.rank" in sql
    for forbidden in ("detail_desc", "image", "SELECT *"):
        assert forbidden not in sql
    assert "p.customer_id = ?" in sql                         # only this customer


def test_hostile_id_never_reaches_sql_text():
    with pytest.raises(QueryError):
        C.validate_customer_id("x' OR '1'='1")
    sql, params = C.build_channel_query("x")
    assert params == ["x"] and "x" not in sql.replace("sales_channel", "").replace("FROM", "").split("WHERE")[1].replace("customer_id", "")


def test_profile_queries_are_parameterised_and_whitelisted():
    for sql, params in (C.build_customer_row_query(CID_A), C.build_channel_query(CID_A), C.build_totals_query(CID_A)):
        assert params == [CID_A] and "customer_id = ?" in sql and CID_A not in sql
    sql, params = C.build_top_query(CID_A, "colour_group_name")
    assert params == [CID_A, 3] and "GROUP BY 1" in sql and "LIMIT ?" in sql
    with pytest.raises(QueryError, match="Unsupported article attribute"):
        C.build_top_query(CID_A, "detail_desc")               # free text is not a profile dimension
    with pytest.raises(QueryError):
        C.build_top_query(CID_A, "colour_group_name; DROP TABLE x")


def test_latest_serving_run_query():
    sql, params = C.build_latest_serving_run_query()
    assert params == ["serving"] and "ORDER BY as_of_date DESC" in sql and "LIMIT 1" in sql


# ------------------------------------------------------------------------------------------ pure logic
def test_preferred_channel_band_is_inclusive_like_the_customer_mart():
    f = C.preferred_channel
    assert f(0, 0, 0.4, 0.6) == "(unknown)"
    assert f(4, 6, 0.4, 0.6) == "both" and f(6, 4, 0.4, 0.6) == "both"        # exactly on the edges
    assert f(7, 3, 0.4, 0.6) == "store" and f(3, 7, 0.4, 0.6) == "online"
    assert f(5, 0, 0.4, 0.6) == "store" and f(0, 5, 0.4, 0.6) == "online"


def test_activity_flags_use_the_windows_open_on_the_left():
    as_of = dt.date(2020, 9, 22)
    f = C.activity_flags
    assert f(as_of - dt.timedelta(days=89), as_of, 90, 180)["is_active"] is True
    assert f(as_of - dt.timedelta(days=90), as_of, 90, 180)["is_active"] is False          # (as_of - 90, as_of]
    assert f(as_of - dt.timedelta(days=179), as_of, 90, 180)["is_lapsed"] is False
    assert f(as_of - dt.timedelta(days=180), as_of, 90, 180)["is_lapsed"] is True
    mid = f(as_of - dt.timedelta(days=120), as_of, 90, 180)
    assert (mid["is_active"], mid["is_lapsed"], mid["days_since_last_purchase"]) == (False, False, 120)
    assert f(None, as_of, 90, 180) == {"days_since_last_purchase": None, "is_active": False, "is_lapsed": False}


def test_shape_top_shares_add_up_to_at_most_one():
    out = C.shape_top([("x", 3.0, 2), ("y", 1.0, 1)], 5.0)
    assert [o["sales_share"] for o in out] == [0.6, 0.2] and C.shape_top([("x", 1.0, 1)], None)[0]["sales_share"] is None


# ------------------------------------------------------------------------------------------ recommend_for_customer
def test_recommend_returns_only_this_customers_latest_blend_list(rctx):
    r = C.recommend_for_customer(CID_A, ctx=rctx)
    assert r["model"] == "blend" and r["run_id"] == "serving_2020-09-22" and r["as_of_date"] == "2020-09-22"
    assert r["data_through"] == "2020-09-22" and r["k"] == 12 and r["row_count"] == 12 and not r["truncated"]
    assert [d["rank"] for d in r["data"]] == list(range(1, 13))
    assert {d["article_id"] for d in r["data"]} == {f"A{i:02d}" for i in range(1, 13)}     # no B, P (other model) or O (old run)
    first = r["data"][0]
    assert first["reason"] == "repurchase" and first["reason_detail"] and first["product_name"] == "Tee"
    assert (first["product_type"], first["product_group"], first["index_group"], first["colour_group"],
            first["department"]) == ("T-shirt", "Upper", "Ladieswear", "Black", "Jersey")
    assert not any("image" in k or "detail_desc" in k for k in first)
    assert any("baseline recommender (popularity / repurchase / bought-together blend)" in n for n in r["notes"])
    assert not any("synthetic" in n.lower() for n in r["notes"])          # the caveat text is not hard-coded to the sample
    assert CID_B not in str(r) and "B01" not in str(r)                    # nothing of another customer


def test_recommend_k_limits_the_list_and_row_cap_truncates(tmp_path):
    ctx = make_ctx(tmp_path, max_rows=5)
    try:
        r = C.recommend_for_customer(CID_A, 3, ctx=ctx)
        assert [d["rank"] for d in r["data"]] == [1, 2, 3] and not r["truncated"]
        r = C.recommend_for_customer(CID_A, 12, ctx=ctx)
        assert r["row_count"] == 5 and r["truncated"] and any("FDP_MAX_ROWS=5" in n for n in r["notes"])
        with pytest.raises(T.FdpError, match="k must be"):
            C.recommend_for_customer(CID_A, 13, ctx=ctx)
    finally:
        ctx.db.close()


def test_recommend_unknown_customer_is_refused_without_a_fallback_list(rctx):
    with pytest.raises(T.FdpError) as exc:
        C.recommend_for_customer("f" * 64, ctx=rctx)
    msg = str(exc.value)
    assert "ffffffff..." in msg and "f" * 20 not in msg                         # only the first 8 characters are echoed
    assert "FULL 64-character" in msg and "No customer was guessed" in msg
    with pytest.raises(T.FdpError, match="customer_id must"):
        C.recommend_for_customer("not a hash!", ctx=rctx)


def test_recommend_known_customer_without_recommendations_says_so(rctx):
    r = C.recommend_for_customer(CID_C, ctx=rctx)
    assert r["data"] == [] and r["row_count"] == 0 and any("no recommendations" in n for n in r["notes"])


def test_recommend_flags_cold_start_lists(rctx):
    r = C.recommend_for_customer(CID_B, ctx=rctx)
    assert all(d["reason"] == "age_band_popularity" for d in r["data"]) and any("cold start" in n for n in r["notes"])


def test_recommend_without_a_serving_run_is_actionable(tmp_path):
    ctx = make_ctx(tmp_path)
    ctx.db.close()
    con = duckdb.connect(str(ctx.settings.duckdb_path))
    con.execute("DELETE FROM reco.reco_runs WHERE kind = 'serving'")
    con.close()
    ctx = T.Context(ctx.settings, ctx.registry, Database(ctx.settings.duckdb_path, 300, 5), None)
    try:
        with pytest.raises(T.FdpError, match="reco.baselines"):
            C.recommend_for_customer(CID_A, ctx=ctx)
    finally:
        ctx.db.close()


def test_customer_tools_refuse_under_a_data_scope(rctx, monkeypatch):
    monkeypatch.setenv("FDP_SCOPE", "age_band=25-34")
    with pytest.raises(T.FdpError, match="data scope"):
        C.recommend_for_customer(CID_A, ctx=rctx)
    with pytest.raises(T.FdpError, match="data scope"):
        C.get_customer_profile(CID_A, ctx=rctx)


# ------------------------------------------------------------------------------------------ get_customer_profile
def test_profile_aggregates_match_hand_computed_values(rctx):
    p = C.get_customer_profile(CID_A, ctx=rctx)
    pur = p["purchases"]
    assert (pur["first_purchase_date"], pur["last_purchase_date"], pur["days_since_last_purchase"]) == ("2020-08-01", "2020-09-10", 12)
    assert (pur["visits"], pur["lines"]) == (3, 4) and pur["sales"] == pytest.approx(1.75) and pur["sales_unit"] == "price index"
    by = {c["sales_channel"]: c for c in p["channels"]}
    assert (by["Store"]["visits"], by["Store"]["lines"], by["Online"]["visits"]) == (2, 3, 1)
    assert by["Store"]["sales"] == pytest.approx(1.25) and by["Store"]["visit_share"] == pytest.approx(2 / 3, abs=1e-4)
    assert p["preferred_channel"] == "store"                                   # 2/3 > 0.6
    assert p["attributes"] == {"age_band": "25-34", "club_member_status": "ACTIVE", "fashion_news_frequency": "NONE"}
    tops = p["top_colour_groups"]
    assert tops[0] == {"value": "Black", "sales": pytest.approx(1.35), "sales_share": pytest.approx(1.35 / 1.75, abs=1e-4), "lines": 3}
    assert [t["value"] for t in p["top_index_groups"]] == ["Ladieswear", "Menswear"]
    assert len(p["top_product_groups"]) == 3 and p["top_product_groups"][0]["value"] == "Upper"
    assert p["flags"] == {"is_new_customer_reportable": True, "is_active": True, "active_window_days": 90,
                          "is_lapsed": False, "lapsed_window_days": 180}
    assert any("BR05" in n and "ASSUMED" in n for n in p["notes"])             # channel fields carry the caveat
    assert "article_id" not in str(p) and CID_B not in str(p)                  # aggregates only, nobody else


def test_profile_thresholds_come_from_the_dbt_vars(tmp_path):
    ctx = make_ctx(tmp_path, dbt=DBT_PROJECT.replace("active_window_days: 90", "active_window_days: 7")
                   .replace("lapsed_window_days: 180", "lapsed_window_days: 10")
                   .replace("preferred_channel_both_max: 0.6", "preferred_channel_both_max: 0.7"))
    try:
        p = C.get_customer_profile(CID_A, ctx=ctx)
        assert p["flags"]["active_window_days"] == 7 and p["flags"]["is_active"] is False        # 12 days ago
        assert p["flags"]["lapsed_window_days"] == 10 and p["flags"]["is_lapsed"] is True
        assert p["preferred_channel"] == "both"                                                 # 2/3 inside [0.4, 0.7]
    finally:
        ctx.db.close()


def test_profile_missing_vars_and_unknown_customer(tmp_path, rctx):
    with pytest.raises(T.FdpError, match="Customer ffffffff... was not found"):
        C.get_customer_profile("f" * 64, ctx=rctx)
    ctx = make_ctx(_sub(tmp_path, "novars"), dbt="vars:\n  as_of_date: '2020-09-22'\n")
    try:
        with pytest.raises(T.FdpError, match="dbt vars"):
            C.get_customer_profile(CID_A, ctx=ctx)
    finally:
        ctx.db.close()


def test_profile_of_customer_without_purchases(rctx):
    p = C.get_customer_profile(CID_C, ctx=rctx)
    assert p["purchases"]["visits"] == 0 and p["purchases"]["lines"] == 0 and p["purchases"]["last_purchase_date"] is None
    assert p["flags"]["is_active"] is False and p["flags"]["is_lapsed"] is False and p["channels"] == []
    assert p["preferred_channel"] == "(unknown)" and p["top_product_groups"] == []
    assert not any("BR05" in n for n in p["notes"])                             # no channel fields returned, no caveat


# ------------------------------------------------------------------------------------------ A10
def test_a10_detector_fires_only_when_blend_is_strictly_lower():
    assert AL.detect_reco_underperformance(0.020, 0.025)["gap"] == pytest.approx(-0.005)
    assert AL.detect_reco_underperformance(0.025, 0.025) is None                       # equal does not fire
    assert AL.detect_reco_underperformance(0.030, 0.025) is None
    assert AL.detect_reco_underperformance(None, 0.025) is None and AL.detect_reco_underperformance(0.02, None) is None
    assert AL.detect_reco_underperformance(0.0, 0.0) is None


def test_a10_shape_weak_segments_sorted_and_filtered():
    cols = ["breakdown", "age_band", "activity_level", "map_at_12", "customers_evaluated", "lift_vs_popularity_map"]
    rows = [("age_band", "55+", "(All)", 0.01, 10, 0.5), ("age_band", "<25", "(All)", 0.03, 10, 1.2),
            ("activity_level", "(All)", "lapsed", 0.005, 5, 0.25), ("age_band", "35-44", "(All)", 0.02, 7, 1.0),
            ("age_band", "Unknown", "(All)", 0.02, 7, None)]
    out = AL.shape_weak_segments(rows, ["age_band", "activity_level"], cols)
    assert [(o["breakdown"], o["segment"]) for o in out] == [("activity_level", "lapsed"), ("age_band", "55+")]
    assert out[0]["lift_vs_popularity_map"] == 0.25 and out[1]["customers"] == 10


def test_a10_fires_with_warning_and_evidence(tmp_path):
    ctx = make_ctx(tmp_path, blend=0.015, popularity=0.02)
    try:
        found, detail = AL.rule_a10(ctx.db, ctx.registry.specs, certified_only=True)
        assert len(found) == 1 and found[0]["rule"] == "A10" and found[0]["severity"] == "warning"
        ev = found[0]["evidence"]
        assert ev["blend_map_at_12"] == 0.015 and ev["popularity_map_at_12"] == 0.02 and ev["run_id"] == "eval_x"
        assert [s["segment"] for s in ev["weak_segments"]] == ["55+"] and found[0]["action"] and found[0]["cause"]
        assert detail["fired"] is True and detail["segments_below_popularity"] == 1
    finally:
        ctx.db.close()


def test_a10_does_not_fire_when_equal_or_better_but_still_lists_weak_segments(tmp_path):
    for blend in (0.02, 0.03):
        ctx = make_ctx(_sub(tmp_path, f"b{int(blend * 100)}"), blend=blend, popularity=0.02)
        try:
            found, detail = AL.rule_a10(ctx.db, ctx.registry.specs, certified_only=True)
            assert found == [] and detail["fired"] is False
            assert [e["segment"] for e in detail["evidence"]] == ["55+"]            # informational evidence stays
        finally:
            ctx.db.close()


def test_a10_empty_or_missing_reco_marts_is_no_data_not_an_error(tmp_path):
    empty = make_ctx(tmp_path, with_marts=False)
    try:
        found, detail = AL.rule_a10(empty.db, empty.registry.specs, certified_only=True)
        assert found == [] and detail["status"] == "no data" and "empty" in detail["reason"]
        out = AL.evaluate_alerts(empty.db, empty.registry.specs, tmp_path / "none.json", certified_only=True)
        assert out["rules"]["A10"]["status"] == "no data" and out["rules"]["A10"]["alerts"] == 0
    finally:
        empty.db.close()


def test_a10_missing_table_and_missing_domain_and_certified_gate(tmp_path):
    ctx = make_ctx(tmp_path)
    try:
        assert AL.rule_a10(ctx.db, {}, True)[1]["status"] == "no data"
        specs = dict(ctx.registry.specs)
        specs["reco"].metrics["map_at_12"].status = "draft"
        found, detail = AL.rule_a10(ctx.db, specs, certified_only=True)
        assert found == [] and detail["status"] == "skipped" and "not certified" in detail["reason"]
        assert "fired" in AL.rule_a10(ctx.db, specs, certified_only=False)[1]
    finally:
        ctx.db.close()
    con = duckdb.connect(str(ctx.settings.duckdb_path))
    con.execute("DROP TABLE gold.mart_reco_metrics_period")
    con.close()
    db = Database(ctx.settings.duckdb_path, 300, 5)
    try:
        found, detail = AL.rule_a10(db, spec_dicts(), certified_only=False)
        assert found == [] and detail["status"] == "no data" and "not readable" in detail["reason"]
    finally:
        db.close()


def spec_dicts():
    return {"reco": spec_from_dict(copy.deepcopy(RECO_SPEC))}


def test_a10_rule_status_is_per_rule_and_other_rules_are_unaffected(rctx):
    out = AL.evaluate_alerts(rctx.db, rctx.registry.specs, rctx.settings.run_results_path, certified_only=True)
    assert set(out["rules"]) == {"A1", "A2", "A5", "A8", "A9", "A10"} and out["not_yet_implemented"] == []
    assert out["rules"]["A10"]["status"] == "ok" and out["rules"]["A1"]["alerts"] == 0     # reco is skipped by A1
    assert out["rules"]["A2"]["status"] == "skipped"                                       # no run_results.json here


# ------------------------------------------------------------------------------------------ no-daily domain
def test_domain_without_daily_loads_and_validates(reco_spec):
    assert reco_spec.has_daily is False and reco_spec.daily_dimensions() == []
    assert [k.id for k in reco_spec.key_dimensions()] == ["model"]
    assert not any(d.in_daily_mart for d in reco_spec.dimensions.values())
    assert R.validate_spec(reco_spec).ok
    assert reco_spec.valid_period_types() is None


def test_domain_without_daily_still_requires_the_other_tables_and_forbids_daily_columns():
    raw = copy.deepcopy(RECO_SPEC)
    del raw["tables"]["periods"]
    assert any("tables.periods is missing" in e for e in R.validate_spec(spec_from_dict(raw)).errors)
    raw = copy.deepcopy(RECO_SPEC)
    raw["metrics"]["map_at_12"]["daily_column"] = "map_at_12"
    assert any("no tables.daily" in e for e in R.validate_spec(spec_from_dict(raw)).errors)
    raw = copy.deepcopy(RECO_SPEC)
    raw["dimensions"]["age_band"]["always_present"] = True                       # explicit key flag is honoured
    assert [k.id for k in spec_from_dict(raw).key_dimensions()] == ["model", "age_band"]
    raw["dimensions"]["model"]["always_present"] = False
    assert [k.id for k in spec_from_dict(raw).key_dimensions()] == ["age_band"]


def test_standard_domains_are_untouched_by_the_key_dimension_convention(spec):
    assert spec.has_daily and spec.key_dimensions() == [] and spec.valid_period_types() == ["ltd", "week", "month"]


def test_validate_db_skips_the_missing_daily_table(tmp_path, reco_spec):
    path = build_reco_db(tmp_path / "wv.duckdb")
    con = duckdb.connect(str(path), read_only=True)
    try:
        assert R.validate_db(reco_spec, con).ok
        reco_spec.metrics["map_at_12"].column = "nope"
        assert any("'nope' missing" in e for e in R.validate_db(reco_spec, con).errors)
    finally:
        con.close()


def test_period_query_for_a_no_daily_domain(reco_spec):
    sql, params = build_period_query(reco_spec, ["map_at_12"], "validation_window")
    assert params == ["validation_window", "validation_window", "(All)"]                  # no labels: the latest period
    assert "SELECT period_label FROM \"gold\".\"mart_reco_period\"" in sql and "ORDER BY period_sort DESC" in sql
    assert '"model"' in sql.split("FROM")[0] and "breakdown = ?" in sql
    sql, params = build_period_query(reco_spec, ["map_at_12"], "validation_window", ["2020-09-16..2020-09-22"], "age_band",
                                     {"model": ["blend"], "age_band": ["55+"]})
    assert params == ["validation_window", "2020-09-16..2020-09-22", "age_band", "blend", "55+"]
    assert '"model" IN (?)' in sql and '"age_band" IN (?)' in sql
    # breakdown='model' is the same as no breakdown: the model is always in the rows
    assert build_period_query(reco_spec, ["map_at_12"], "validation_window", None, "model") == \
        build_period_query(reco_spec, ["map_at_12"], "validation_window")
    with pytest.raises(QueryError, match="Unknown value 'zzz'"):
        build_period_query(reco_spec, ["map_at_12"], "validation_window", None, None, {"model": ["zzz"]})
    with pytest.raises(QueryError, match="age_band"):
        build_period_query(reco_spec, ["map_at_12"], "validation_window", None, None, {"age_band": ["55+"]})   # needs the breakdown


def test_period_type_check_is_domain_aware(reco_spec, spec):
    with pytest.raises(QueryError, match="Unknown period_type"):
        build_period_query(spec, ["sales"], "validation_window", ["x"])               # a sales domain does not serve it
    build_period_query(reco_spec, ["map_at_12"], "ltd")                                # undeclared: the database decides
    with pytest.raises(QueryError, match="Unknown period_type"):
        build_period_query(reco_spec, ["map_at_12"], "bad type!")


def test_daily_builder_refuses_a_no_daily_domain(reco_spec):
    with pytest.raises(QueryError, match="no daily grain"):
        build_daily_query(reco_spec, ["map_at_12"], "2020-09-01", "2020-09-22")


def test_query_metrics_on_reco_returns_one_row_per_model(rctx):
    r = T.query_metrics(["map_at_12", "lift_vs_popularity_map"], "validation_window", domain="reco", ctx=rctx)
    assert r["domain"] == "reco" and r["breakdown"] == "(All)" and r["period"]["periods"] == ["2020-09-16..2020-09-22"]
    assert sorted(d["keys"]["model"] for d in r["data"]) == ["blend", "popularity"]
    by = {d["keys"]["model"]: d for d in r["data"]}
    assert by["blend"]["metrics"]["map_at_12"] == 0.03 and by["popularity"]["metrics"]["lift_vs_popularity_map"] == 1.0
    assert any("no total row across model" in n for n in r["notes"])
    r2 = T.query_metrics(["map_at_12"], "validation_window", breakdown="model", domain="reco", ctx=rctx)   # model is always there
    assert r2["breakdown"] == "(All)" and r2["row_count"] == 2
    r3 = T.query_metrics(["map_at_12"], "validation_window", breakdown="age_band", filters={"model": ["blend"]},
                         domain="reco", ctx=rctx)
    assert r3["breakdown"] == "age_band" and {d["value"] for d in r3["data"]} == {"<25", "55+"}
    assert {d["keys"]["model"] for d in r3["data"]} == {"blend"}
    assert any("never sum segments" in n for n in r3["notes"])


def test_shape_rows_carry_the_key_only_for_key_domains(reco_spec, spec):
    cols = ["period_type", "period_label", "period_start", "period_end", "is_partial", "data_through", "breakdown", "model",
            "map_at_12"]
    row = ("validation_window", "w", dt.date(2020, 9, 16), dt.date(2020, 9, 22), False, dt.date(2020, 9, 22), "(All)", "blend", 0.5)
    assert shape_period_rows(reco_spec, ["map_at_12"], cols, [row])[0]["keys"] == {"model": "blend"}
    assert "keys" not in shape_period_rows(spec, ["sales"], ["period_type", "period_label", "period_start", "period_end",
                                                            "is_partial", "data_through", "breakdown", "sales"],
                                           [("ltd", "LTD", None, None, False, None, "(All)", 1.0)])[0]


def test_daily_trend_breakdown_compare_and_rca_are_refused_with_the_alternative(rctx):
    with pytest.raises(T.FdpError, match="reco has no daily grain.*query_metrics"):
        T.query_daily(["map_at_12"], "2020-09-01", "2020-09-22", domain="reco", ctx=rctx)
    with pytest.raises(T.FdpError, match="reco has no daily grain"):
        A.get_trend("map_at_12", "week", "2020-09-01", "2020-09-22", domain="reco", ctx=rctx)
    with pytest.raises(T.FdpError, match="reco has no daily grain"):
        A.get_breakdown("map_at_12", "validation_window", "2020-09-16..2020-09-22", ["age_band"], domain="reco", ctx=rctx)
    for fn in (A.compare_periods, A.analyze_rca):
        with pytest.raises(T.FdpError, match="evaluation runs.*not comparable time periods.*breakdown"):
            fn("map_at_12", "validation_window", "a", "b", domain="reco", ctx=rctx)


def test_catalogue_tools_work_for_reco(rctx):
    lm = T.list_metrics("reco", ctx=rctx)
    assert lm["has_daily_grain"] is False and lm["period_types"] == ["validation_window"]
    assert all(m["queryable_with"] == ["query_metrics"] for m in lm["metrics"])
    lp = T.list_periods("reco", "validation_window", ctx=rctx)
    assert [p["period"] for p in lp["data"]] == ["2020-09-16..2020-09-22"] and not lp["data"][0]["is_partial"]
    assert any("No periods of type 'week'" in n for n in T.list_periods("reco", "week", ctx=rctx)["notes"])
    ds = T.get_data_status("reco", ctx=rctx)
    assert ds["data"][0]["source"] == "reco_eval" and ds["data_through"] == "2020-09-22"
    ex = T.explain_metric("map_at_12", "reco", ctx=rctx)
    assert ex["available_in"] == ["query_metrics"] and any("no daily grain" in c for c in ex["caveats"])
