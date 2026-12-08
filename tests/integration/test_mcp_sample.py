"""fdp_mcp on a built warehouse (sample by default; FDP_DUCKDB_PATH / FDP_TARGET select another file).

Tool functions are called directly with require_certified=False because metrics are still `draft` until QA
certifies them. Only aggregates are compared; no raw rows are printed.
"""
import asyncio
import json
import os
import re
import sys

import duckdb
import pytest
from fdp_mcp import tools as T
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

KW = {"require_certified": False}
SERVED_TOOLS = ["list_metrics", "list_periods", "query_metrics", "query_daily", "get_data_status", "explain_metric",
                "list_alerts", "describe_table", "describe_column", "get_business_rules",
                "get_breakdown", "get_trend", "compare_periods", "analyze_rca", "get_question_tree",
                "recommend_for_customer", "get_customer_profile",
                "search_knowledge", "search_articles", "similar_articles"]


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


def test_ltd_total_row_matches_silver(ctx, direct):
    r = T.query_metrics(["sales", "units", "avg_item_price", "active_customers"], "ltd", ctx=ctx, **KW)
    assert r["row_count"] == 1 and r["breakdown"] == "(All)" and r["data_through"] == "2020-09-22"
    row = r["data"][0]
    assert row["period"] == "LTD" and row["value"] == "(All)" and not row["is_partial"]
    sales, units, customers = direct.execute(
        "SELECT sum(price), count(*), count(DISTINCT customer_id) FROM silver.transactions").fetchone()
    m = row["metrics"]
    assert m["sales"] == pytest.approx(sales, rel=1e-6, abs=1e-3)
    assert m["units"] == units and m["active_customers"] == customers
    assert m["avg_item_price"] == pytest.approx(sales / units, rel=1e-5)
    assert any("price index" in n for n in r["notes"])
    # the "not certified yet" note appears exactly when a metric is still draft (certification: evals/sales)
    assert any("not certified" in n for n in r["notes"]) == any(x["status"] != "certified" for x in r["metrics"])


def test_breakdown_by_channel_matches_direct_sql_and_carries_caveat(ctx, direct):
    r = T.query_metrics(["sales", "online_share"], "ltd", breakdown="sales_channel", ctx=ctx, **KW)
    expected = dict(direct.execute("SELECT sales_channel, sum(price) FROM silver.transactions GROUP BY 1").fetchall())
    got = {x["value"]: x["metrics"]["sales"] for x in r["data"]}
    assert set(got) == set(expected) == {"Store", "Online"}
    for k, v in expected.items():
        assert got[k] == pytest.approx(v, rel=1e-6, abs=1e-3)
    total = T.query_metrics(["sales", "online_share"], "ltd", ctx=ctx, **KW)["data"][0]["metrics"]
    assert sum(got.values()) == pytest.approx(total["sales"], rel=1e-6)          # additive across ONE dimension
    assert total["online_share"] == pytest.approx(expected["Online"] / sum(expected.values()), rel=1e-5)
    assert any("BR05" in n and "ASSUMED" in n for n in r["notes"])               # automatic channel caveat


def test_non_additive_total_is_not_the_sum_of_channels(ctx):
    total = T.query_metrics(["active_customers"], "ltd", ctx=ctx, **KW)["data"][0]["metrics"]["active_customers"]
    parts = T.query_metrics(["active_customers"], "ltd", breakdown="sales_channel", ctx=ctx, **KW)
    assert sum(p["metrics"]["active_customers"] for p in parts["data"]) >= total


def test_two_dimensions_on_period_mart_refused(ctx):
    with pytest.raises(T.FdpError, match="query_daily"):
        T.query_metrics(["sales"], "ltd", breakdown=["sales_channel", "age_band"], ctx=ctx, **KW)


def test_weekly_trend_through_query_daily_adds_up_to_ltd(ctx):
    r = T.query_daily(["sales", "units"], "2018-09-20", "2020-09-22", "week", ctx=ctx, **KW)
    assert not r["truncated"] and r["row_count"] > 50
    assert r["data"][0]["period_start"] <= "2018-09-24"
    ltd = T.query_metrics(["sales", "units"], "ltd", ctx=ctx, **KW)["data"][0]["metrics"]
    assert sum(d["metrics"]["sales"] for d in r["data"]) == pytest.approx(ltd["sales"], rel=1e-5)
    assert sum(d["metrics"]["units"] for d in r["data"]) == ltd["units"]
    two = T.query_daily(["sales"], "2020-03-01", "2020-03-31", "week", ["sales_channel"], ctx=ctx, **KW)
    assert {d["sales_channel"] for d in two["data"]} == {"Store", "Online"}
    with pytest.raises(T.FdpError, match="non_additive"):
        T.query_daily(["visits"], "2020-03-01", "2020-03-31", ctx=ctx, **KW)


def test_week_matches_period_mart(ctx):
    wk = T.list_periods("sales", "week", ctx=ctx)["data"]
    label = next(w["period"] for w in wk if not w["is_partial"] and w["period_start"] >= "2020-03-01")
    start = next(w for w in wk if w["period"] == label)
    via_period = T.query_metrics(["sales"], "week", [label], ctx=ctx, **KW)["data"][0]["metrics"]["sales"]
    via_daily = T.query_daily(["sales"], start["period_start"], start["period_end"], "week", ctx=ctx, **KW)["data"]
    assert len(via_daily) == 1 and via_daily[0]["metrics"]["sales"] == pytest.approx(via_period, rel=1e-6)


def test_default_certified_policy_refuses_draft(ctx):
    drafts = [m for m in ctx.registry.spec("sales").metrics.values() if m.status != "certified"]
    if not drafts:
        pytest.skip("all metrics are certified")
    with pytest.raises(T.FdpError, match="certified"):
        T.query_metrics([drafts[0].id], "ltd", ctx=ctx, require_certified=True)


def test_explain_metric_and_describe_column(ctx):
    e = T.explain_metric("online_share", "sales", ctx=ctx)
    assert e["formula"] == "online_sales / sales" and e["components"] == ["online_sales", "sales"]
    assert any(r["id"] == "BR05" and r.get("confirmed") is False for r in e["rules"])
    assert all(d.get("definition") for d in e["depends_on"])
    c = T.describe_column("silver.transactions", "price", ctx=ctx)
    assert "price index" in (c["unit"] or "") and {"sales", "avg_item_price"} <= {m["metric"] for m in c["used_by_metrics"]}
    assert T.describe_table("gold.mart_sales_metrics_period", ctx=ctx)["column_count"] > 10


def test_status_alerts_rules_and_lists(ctx):
    assert {d["source"] for d in T.get_data_status("sales", ctx=ctx)["data"]} == {"transactions", "customers", "articles"}
    a = T.list_alerts(ctx=ctx)
    assert a["rules"]["A1"]["status"] == "ok" and a["as_of_date"] == "2020-09-22"
    assert [r["id"] for r in T.get_business_rules("mapping", ctx=ctx)["rules"]] == ["BR05", "BR11"]   # BR11 names the mapping
    ids = {m["id"] for m in T.list_metrics("sales", ctx=ctx)["metrics"]}
    assert {"sales", "units", "visits", "active_customers", "online_share"} <= ids


# ------------------------------------------------------------------------------------------ protocol smoke
def _readme_tool_names() -> set[str]:
    text = (SETTINGS.repo_root / "docs" / "design.md").read_text(encoding="utf-8")
    section = text.split("## 8. MCP tools", 1)[1].split("\n## 9.", 1)[0]
    names = set()
    for line in section.splitlines():
        if line.startswith("|") and "`" in line:
            names |= set(re.findall(r"`([a-z_]+)\(", line.split("|")[1]))
    return names


def test_protocol_smoke_stdio_subprocess():
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "fdp_mcp.server"], cwd=str(SETTINGS.repo_root),
        env={**os.environ, "FDP_DUCKDB_PATH": str(SETTINGS.duckdb_path)})

    async def run():
        async with Client(params) as client:
            tools = await client.list_tools()
            status = await client.call_tool("get_data_status", {})
            refused = await client.call_tool("query_metrics", {"metrics": ["sales"], "period_type": "ltd"})
            return client.instructions, [t.name for t in tools.tools], status, refused

    instructions, names, status, refused = asyncio.run(asyncio.wait_for(run(), 120))
    assert sorted(names) == sorted(SERVED_TOOLS) and len(names) == 20
    assert set(names) <= _readme_tool_names()                       # every served tool is documented in design.md section 8
    assert "price index" in instructions.lower() or "PRICE INDEX" in instructions
    assert not status.is_error
    payload = json.loads(status.content[0].text)
    assert payload["data_through"] == "2020-09-22" and payload["row_count"] == 3
    certified = all(m.status == "certified" for m in T.build_context(SETTINGS).registry.spec("sales").metrics.values())
    if not certified:                                                # default policy: drafts are refused, with a reason
        assert refused.is_error and "certified" in refused.content[0].text
