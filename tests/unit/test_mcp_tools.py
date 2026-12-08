"""Tool functions on the synthetic warehouse: envelopes, refusals, caveats, truncation."""
import dataclasses

import pytest
from fdp_mcp import tools as T
from fdp_mcp.db import Database
from fdp_mcp.scope import request_scope

D = {"domain": "demo"}


def test_query_metrics_total_and_envelope(ctx):
    r = T.query_metrics(["sales", "avg_item_price"], "ltd", ctx=ctx, **D)
    assert r["data_through"] == "2020-03-15" and r["period"] == {"period_type": "ltd", "periods": ["LTD"]}
    assert r["breakdown"] == "(All)" and r["truncated"] is False and r["row_count"] == 1
    assert r["data"][0]["metrics"] == {"sales": 100.0, "avg_item_price": 2.0}
    assert [m["status"] for m in r["metrics"]] == ["certified", "certified"]
    assert not any("CAVEAT BR05" in n for n in r["notes"])           # no channel involved


def test_draft_refused_when_certification_required_and_overridable(ctx):
    with pytest.raises(T.FdpError, match="not certified"):
        T.query_metrics(["online_share"], "ltd", ctx=ctx, **D)
    r = T.query_metrics(["online_share"], "ltd", ctx=ctx, require_certified=False, **D)
    assert r["data"][0]["metrics"]["online_share"] == pytest.approx(0.3)
    assert r["data"][0]["display"]["online_share"] == "30.0%"
    assert r["metrics"][0]["status"] == "draft" and any("draft" in n for n in r["notes"])


def test_channel_caveat_attached_automatically(ctx):
    by_channel = T.query_metrics(["sales"], "ltd", breakdown="sales_channel", ctx=ctx, **D)
    assert any("BR05" in n and "ASSUMED" in n for n in by_channel["notes"])
    assert {r["value"] for r in by_channel["data"]} == {"Store", "Online"}
    assert any("never be summed" in n for n in by_channel["notes"])
    share = T.query_metrics(["online_share"], "ltd", ctx=ctx, require_certified=False, **D)
    assert any("BR05" in n for n in share["notes"])                 # via depends_on sales_channel
    daily = T.query_daily(["sales"], "2020-03-01", "2020-03-31", "week", ["sales_channel"], ctx=ctx, **D)
    assert any("BR05" in n for n in daily["notes"])
    plain = T.query_daily(["sales"], "2020-03-01", "2020-03-31", "week", ctx=ctx, **D)
    assert not any("BR05" in n for n in plain["notes"])


def test_share_by_its_own_dimension_is_flagged(ctx):
    r = T.query_metrics(["online_share"], "ltd", breakdown="sales_channel", ctx=ctx, require_certified=False, **D)
    assert any("by construction" in n for n in r["notes"])


def test_breakdown_filter_and_multi_dimension_refusal(ctx):
    r = T.query_metrics(["sales"], "ltd", breakdown="index_group", filters={"index_group": ["Men"]}, ctx=ctx, **D)
    assert [(x["value"], x["metrics"]["sales"]) for x in r["data"]] == [("Men", 40.0)]
    with pytest.raises(T.FdpError, match="query_daily"):
        T.query_metrics(["sales"], "ltd", breakdown=["index_group", "sales_channel"], ctx=ctx, **D)
    with pytest.raises(T.FdpError, match="Valid dimensions"):
        T.query_metrics(["sales"], "ltd", breakdown="region", ctx=ctx, **D)


def test_breakdown_rows_do_not_add_up_for_distinct_counts(ctx):
    kw = {"ctx": ctx, "require_certified": False, **D}
    total = T.query_metrics(["visits"], "ltd", **kw)["data"][0]["metrics"]["visits"]
    parts = T.query_metrics(["visits"], "ltd", breakdown="sales_channel", **kw)
    assert total == 40 and sum(p["metrics"]["visits"] for p in parts["data"]) == 42
    assert any("never be summed" in n for n in parts["notes"])


def test_query_daily_week_trend(ctx):
    r = T.query_daily(["sales", "units"], "2020-03-01", "2020-03-31", "week", ctx=ctx, **D)
    assert [(d["period_start"], d["metrics"]["sales"]) for d in r["data"]] == [("2020-03-02", 17.0), ("2020-03-09", 10.0)]
    assert r["period"]["grain"] == "week" and any("ISO weeks" in n for n in r["notes"])


def test_query_daily_refusals(ctx):
    with pytest.raises(T.FdpError, match="non_additive"):
        T.query_daily(["visits"], "2020-03-01", "2020-03-31", ctx=ctx, require_certified=False, **D)
    with pytest.raises(T.FdpError, match="certified"):
        T.query_daily(["lines"], "2020-03-01", "2020-03-31", ctx=ctx, **D)


def test_truncation_flag_and_note(ctx):
    small = dataclasses.replace(ctx, db=Database(ctx.settings.duckdb_path, max_rows=1, timeout_s=5))
    small.settings = dataclasses.replace(ctx.settings, max_rows=1)
    r = T.query_daily(["sales"], "2020-03-01", "2020-03-31", "day", ctx=small, **D)
    assert r["truncated"] is True and r["row_count"] == 1 and any("truncated" in n for n in r["notes"])


def test_unknown_domain_lists_domains(ctx):
    with pytest.raises(T.FdpError, match="Available domains: \\['demo'\\]"):
        T.list_metrics("nope", ctx=ctx)


def test_list_metrics_and_periods_and_status(ctx):
    m = T.list_metrics("demo", ctx=ctx)
    by_id = {x["id"]: x for x in m["metrics"]}
    assert by_id["visits"]["queryable_with"] == ["query_metrics"] and by_id["lines"]["queryable_with"] == ["query_daily"]
    assert by_id["sales"]["queryable_with"] == ["query_metrics", "query_daily"]
    assert m["period_notes"] and m["data_through"] == "2020-03-15"
    p = T.list_periods("demo", "week", ctx=ctx)
    assert p["data"][0]["period"] == "2020-W10"
    with pytest.raises(T.FdpError):
        T.list_periods("demo", "year", ctx=ctx)
    s = T.get_data_status("demo", ctx=ctx)
    assert s["data"][0]["row_count"] == 50 and any("frozen" in n for n in s["notes"])


def test_explain_metric(ctx):
    e = T.explain_metric("online_share", "demo", ctx=ctx)
    assert e["status"] == "draft" and e["components"] == ["online_sales", "sales"]
    assert {d["column"] for d in e["depends_on"]} == {"silver.tx.price", "silver.tx.sales_channel"}
    assert next(d for d in e["depends_on"] if d["column"].endswith("price"))["definition"] == "Scaled price."
    assert {r["id"] for r in e["rules"]} == {"BR01", "BR05"}
    assert any("BR05" in c and "assumed" in c for c in e["caveats"])
    with pytest.raises(T.FdpError, match="Available metrics"):
        T.explain_metric("ghost", "demo", ctx=ctx)


def test_describe_table_and_column(ctx):
    t = T.describe_table("tx", ctx=ctx)
    assert t["table"] == "silver.tx" and {c["column"] for c in t["columns"]} >= {"price", "sales_channel"}
    c = T.describe_column("silver.tx", "price", ctx=ctx)
    assert c["unit"] == "price index" and {m["metric"] for m in c["used_by_metrics"]} >= {"sales", "online_share"}
    c2 = T.describe_column("silver.art", "index_group_name", ctx=ctx)
    assert c2["used_by_dimensions"] == [{"domain": "demo", "dimension": "index_group"}]
    with pytest.raises(T.FdpError, match="Available"):
        T.describe_column("silver.tx", "nope", ctx=ctx)
    with pytest.raises(T.FdpError, match="Unknown table"):
        T.describe_table("silver.nope", ctx=ctx)
    ctx.manifest = None
    with pytest.raises(T.FdpError, match="manifest"):
        T.describe_table("tx", ctx=ctx)


def test_business_rules_topic(ctx):
    allr = T.get_business_rules(ctx=ctx)
    assert allr["row_count"] == 2 and any("BR05" in n for n in allr["notes"])
    assert [r["id"] for r in T.get_business_rules("channel", ctx=ctx)["rules"]] == ["BR05"]
    assert [r["id"] for r in T.get_business_rules("online_share", ctx=ctx)["rules"]] == ["BR05"]
    with pytest.raises(T.FdpError, match="No business rule"):
        T.get_business_rules("zzz", ctx=ctx)


def test_scope_applies_to_tools(ctx):
    with request_scope({"sales_channel": ["Store"]}):
        r = T.query_daily(["sales"], "2020-03-01", "2020-03-31", "month", ctx=ctx, **D)
        assert r["data"][0]["metrics"]["sales"] == 22.0
        assert r["filters"] == {"sales_channel": ["Store"]}
        with pytest.raises(T.FdpError, match="Access denied"):
            T.query_metrics(["sales"], "ltd", ctx=ctx, **D)
