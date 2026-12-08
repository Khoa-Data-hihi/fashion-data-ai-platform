"""Phase 5 MCP tools on the built sample warehouse (read-only): recommend_for_customer, get_customer_profile, alert A10.

Customers are picked by SQL; ids are customer hashes (pseudonymous) and are never printed: messages and failures use the
first 8 characters. Numbers are compared with independent SQL on the silver tables and the reco tables.
"""
import asyncio
import datetime as dt
import json
import os
import sys

import duckdb
import pytest
from fdp_mcp import analysis as A
from fdp_mcp import registry as R
from fdp_mcp import tools as T
from fdp_mcp.customers import REASON_TEXT
from fdp_mcp.customers import get_customer_profile as profile
from fdp_mcp.customers import recommend_for_customer as recommend
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

_probe = duckdb.connect(str(SETTINGS.duckdb_path), read_only=True)
try:
    _has_reco = bool(_probe.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'reco' "
                                    "AND table_name = 'reco_predictions'").fetchone()[0]) \
        and _probe.execute("SELECT count(*) FROM reco.reco_predictions").fetchone()[0] > 0
finally:
    _probe.close()
if not _has_reco:
    pytest.skip("reco tables are empty: run `uv run python -m reco.baselines`", allow_module_level=True)

KW = {"require_certified": False}
VARS = R.load_dbt_vars(SETTINGS.dbt_project_path)
AS_OF = dt.date.fromisoformat(str(VARS["as_of_date"]))


@pytest.fixture(scope="module")
def ctx():
    c = T.build_context(SETTINGS)
    yield c
    c.db.close()


@pytest.fixture(scope="module")
def direct():
    con = duckdb.connect(str(SETTINGS.duckdb_path), read_only=True)
    yield con
    con.close()


def _pick(direct, where: str) -> str:
    """First customer (by id) with a full 12-item serving list that satisfies `where` (SQL on silver aggregates)."""
    row = direct.execute(f"""
        WITH agg AS (SELECT customer_id, max(t_dat) AS last_d, min(t_dat) AS first_d, count(*) AS n
                     FROM silver.transactions GROUP BY 1)
        SELECT a.customer_id FROM agg a
        JOIN (SELECT customer_id FROM reco.reco_predictions WHERE model = 'blend' GROUP BY 1 HAVING count(*) = 12) p
          USING (customer_id)
        WHERE {where} ORDER BY a.customer_id LIMIT 1""").fetchone()
    assert row, f"no sample customer satisfies: {where}"
    return row[0]


@pytest.fixture(scope="module")
def cid(direct):
    return _pick(direct, "n >= 10")


# ------------------------------------------------------------------------------------------ recommend_for_customer
def test_recommend_returns_twelve_ranked_items_with_reasons_and_attributes(ctx, direct, cid):
    r = recommend(cid, ctx=ctx)
    short = cid[:8]
    assert r["customer_id"] == cid and r["model"] == "blend" and r["run_id"].startswith("serving_"), short
    assert r["as_of_date"] == str(AS_OF) and r["data_through"] == "2020-09-22" and r["k"] == 12
    assert r["row_count"] == 12 and not r["truncated"]
    assert [d["rank"] for d in r["data"]] == list(range(1, 13)), short
    assert all(d["reason"] in REASON_TEXT and d["reason_detail"] for d in r["data"]), short
    for d in r["data"]:
        for key in ("product_name", "product_type", "index_group", "colour_group", "department", "product_group"):
            assert d[key], (short, d["rank"], key)
        assert not any(k in d for k in ("detail_desc", "image", "image_url"))
    expected = direct.execute("SELECT article_id, reason FROM reco.reco_predictions WHERE customer_id = ? AND model = 'blend' "
                              "ORDER BY rank", [cid]).fetchall()
    assert [(d["article_id"], d["reason"]) for d in r["data"]] == expected
    assert any("baseline recommender (popularity / repurchase / bought-together blend)" in n for n in r["notes"])
    assert len({d["article_id"] for d in r["data"]}) == 12


def test_recommend_attributes_equal_dim_article(ctx, direct, cid):
    r = recommend(cid, 4, ctx=ctx)
    assert r["row_count"] == 4 and [d["rank"] for d in r["data"]] == [1, 2, 3, 4]
    for d in r["data"]:
        name, ptype, group = direct.execute(
            "SELECT prod_name, product_type_name, index_group_name FROM gold.dim_article WHERE article_id = ?",
            [d["article_id"]]).fetchone()
        assert (d["product_name"], d["product_type"], d["index_group"]) == (name, ptype, group)


def test_recommend_unknown_customer_and_bad_inputs(ctx):
    unknown = "0" * 64
    with pytest.raises(T.FdpError, match="was not found") as exc:
        recommend(unknown, ctx=ctx)
    assert unknown not in str(exc.value)
    with pytest.raises(T.FdpError, match="customer_id"):
        recommend("", ctx=ctx)
    with pytest.raises(T.FdpError, match="k must be"):
        recommend("0" * 64, 0, ctx=ctx)


# ------------------------------------------------------------------------------------------ get_customer_profile
def _independent_profile(direct, cid):
    first, last, lines, sales = direct.execute(
        "SELECT min(t_dat), max(t_dat), count(*), sum(price) FROM silver.transactions WHERE customer_id = ?", [cid]).fetchone()
    visits = direct.execute("SELECT count(*) FROM (SELECT DISTINCT t_dat, sales_channel FROM silver.transactions "
                            "WHERE customer_id = ?)", [cid]).fetchone()[0]
    ch = {c: (v, n, s) for c, v, n, s in direct.execute(
        "SELECT sales_channel, count(DISTINCT t_dat), count(*), sum(price) FROM silver.transactions "
        "WHERE customer_id = ? GROUP BY 1", [cid]).fetchall()}
    top = {}
    for key, col in (("top_product_groups", "product_group_name"), ("top_index_groups", "index_group_name"),
                     ("top_colour_groups", "colour_group_name")):
        top[key] = direct.execute(
            f"SELECT coalesce(a.{col}, '(unknown)') AS v, sum(t.price) AS s FROM silver.transactions t "
            "LEFT JOIN silver.articles a USING (article_id) WHERE t.customer_id = ? GROUP BY 1 ORDER BY s DESC, v LIMIT 3",
            [cid]).fetchall()
    attrs = direct.execute("SELECT age_band, club_member_status, fashion_news_frequency FROM silver.customers "
                           "WHERE customer_id = ?", [cid]).fetchone()
    return first, last, lines, sales, visits, ch, top, attrs


def test_profile_numbers_equal_independent_sql_on_silver(ctx, direct, cid):
    p = profile(cid, ctx=ctx)
    first, last, lines, sales, visits, ch, top, attrs = _independent_profile(direct, cid)
    pur = p["purchases"]
    assert pur["first_purchase_date"] == str(first) and pur["last_purchase_date"] == str(last), cid[:8]
    assert pur["days_since_last_purchase"] == (AS_OF - last).days
    assert pur["visits"] == visits and pur["lines"] == lines
    assert pur["sales"] == pytest.approx(sales, abs=1e-3) and pur["sales_unit"] == "price index"
    got = {c["sales_channel"]: c for c in p["channels"]}
    assert set(got) == set(ch)
    for name, (v, n, s) in ch.items():
        assert (got[name]["visits"], got[name]["lines"]) == (v, n) and got[name]["sales"] == pytest.approx(s, abs=1e-3)
    assert sum(c["visits"] for c in p["channels"]) == visits
    assert p["preferred_channel"] in {"store", "online", "both"}
    for key, rows in top.items():
        assert [t["value"] for t in p[key]] == [v for v, _ in rows], (cid[:8], key)
        for t, (_, s) in zip(p[key], rows, strict=True):
            assert t["sales"] == pytest.approx(s, abs=1e-3) and t["sales_share"] == pytest.approx(s / sales, abs=1e-3)
    assert (p["attributes"]["age_band"], p["attributes"]["club_member_status"],
            p["attributes"]["fashion_news_frequency"]) == attrs
    assert any("BR05" in n and "ASSUMED" in n for n in p["notes"])
    assert "article_id" not in json.dumps(p)                              # aggregates only: no purchase lines


def test_profile_flags_follow_the_dbt_vars(ctx, direct):
    active_n, lapsed_n = int(VARS["active_window_days"]), int(VARS["lapsed_window_days"])
    start = dt.date.fromisoformat(str(VARS["new_customer_start_date"]))
    cases = {
        "active": _pick(direct, f"last_d > DATE '{AS_OF}' - {active_n}"),
        "lapsed": _pick(direct, f"last_d <= DATE '{AS_OF}' - {lapsed_n}"),
    }
    for kind, c in cases.items():
        p = profile(c, ctx=ctx)
        last = dt.date.fromisoformat(p["purchases"]["last_purchase_date"])
        first = dt.date.fromisoformat(p["purchases"]["first_purchase_date"])
        f = p["flags"]
        assert f["active_window_days"] == active_n and f["lapsed_window_days"] == lapsed_n
        assert f["is_active"] == (last > AS_OF - dt.timedelta(days=active_n)), (kind, c[:8])
        assert f["is_lapsed"] == (last <= AS_OF - dt.timedelta(days=lapsed_n)), (kind, c[:8])
        assert f["is_new_customer_reportable"] == (first >= start), (kind, c[:8])
        assert f["is_active"] is (kind == "active") and f["is_lapsed"] is (kind == "lapsed")


def test_profile_unknown_customer(ctx):
    with pytest.raises(T.FdpError, match="was not found"):
        profile("0" * 64, ctx=ctx)


# ------------------------------------------------------------------------------------------ A10
def test_a10_status_on_the_sample_matches_the_reco_mart(ctx, direct):
    out = T.list_alerts(ctx=ctx, **KW)
    rule = out["rules"]["A10"]
    assert rule["status"] == "ok" and "A10" not in out["not_yet_implemented"]
    run, blend, pop = direct.execute(
        "SELECT run_id, max(map_at_12) FILTER (model = 'blend'), max(map_at_12) FILTER (model = 'popularity') "
        "FROM gold.mart_reco_metrics_period WHERE breakdown = '(All)' AND period_sort = "
        "(SELECT max(period_sort) FROM gold.mart_reco_metrics_period) GROUP BY run_id").fetchone()
    assert rule["run_id"] == run and rule["blend_map_at_12"] == pytest.approx(blend, abs=1e-6)
    assert rule["popularity_map_at_12"] == pytest.approx(pop, abs=1e-6)
    fired = [a for a in out["alerts"] if a["rule"] == "A10"]
    assert rule["fired"] is (blend < pop) and len(fired) == (1 if blend < pop else 0)
    if fired:
        assert fired[0]["severity"] == "warning"
    weak = direct.execute("SELECT count(*) FROM gold.mart_reco_metrics_period WHERE model = 'blend' AND breakdown <> '(All)' "
                          "AND lift_vs_popularity_map < 1 AND run_id = ?", [run]).fetchone()[0]
    assert rule["segments_below_popularity"] == weak == len(rule["evidence"])
    assert all(e["lift_vs_popularity_map"] < 1 for e in rule["evidence"])
    # the other rules keep reporting as before
    assert {k: v["status"] for k, v in out["rules"].items() if k != "A10"}["A1"] == "ok"


def test_a10_is_skipped_while_the_metric_is_draft_and_certified_only(ctx):
    spec = ctx.registry.spec("reco")
    out = T.list_alerts(ctx=ctx)
    if spec.metrics["map_at_12"].status == "certified":
        assert out["rules"]["A10"]["status"] == "ok"
    else:
        assert out["rules"]["A10"]["status"] == "skipped"


# ------------------------------------------------------------------------------------------ reco domain
def test_reco_domain_on_the_sample(ctx, direct):
    r = T.query_metrics(["map_at_12"], "validation_window", domain="reco", **KW, ctx=ctx)
    got = {d["keys"]["model"]: d["metrics"]["map_at_12"] for d in r["data"]}
    expected = dict(direct.execute("SELECT model, map_at_12 FROM gold.mart_reco_metrics_period WHERE breakdown = '(All)'").fetchall())
    assert set(got) == set(expected) and r["row_count"] == len(expected)
    for m, v in expected.items():
        assert got[m] == pytest.approx(v, abs=1e-4)
    with pytest.raises(T.FdpError, match="reco has no daily grain"):
        T.query_daily(["map_at_12"], "2020-09-01", "2020-09-22", domain="reco", **KW, ctx=ctx)
    with pytest.raises(T.FdpError, match="evaluation runs"):
        A.analyze_rca("map_at_12", "validation_window", "a", "b", domain="reco", **KW, ctx=ctx)
    tree = A.get_question_tree("where_reco_underperforms", ctx=ctx)
    assert tree["valid"] and tree["root_metric"] == "lift_vs_popularity_map"


# ------------------------------------------------------------------------------------------ protocol
def test_protocol_recommend_and_unknown_customer(direct, cid):
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "fdp_mcp.server"], cwd=str(SETTINGS.repo_root),
        env={**os.environ, "FDP_DUCKDB_PATH": str(SETTINGS.duckdb_path)})

    async def run():
        async with Client(params) as client:
            ok = await client.call_tool("recommend_for_customer", {"customer_id": cid, "k": 2})
            bad = await client.call_tool("recommend_for_customer", {"customer_id": "0" * 64})
            prof = await client.call_tool("get_customer_profile", {"customer_id": cid})
            return ok, bad, prof

    ok, bad, prof = asyncio.run(asyncio.wait_for(run(), 120))
    assert not ok.is_error and json.loads(ok.content[0].text)["row_count"] == 2
    assert bad.is_error and "was not found" in bad.content[0].text            # the message reaches the client
    assert not prof.is_error and json.loads(prof.content[0].text)["purchases"]["lines"] > 0
