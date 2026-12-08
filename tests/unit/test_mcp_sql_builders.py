"""Pure builders and shapers: SQL shape, bound parameters, refusals, injection attempts. No database."""
import pytest
from fdp_mcp.sql_builders import (
    QueryError,
    build_daily_query,
    build_period_query,
    shape_daily_rows,
    shape_period_rows,
)

PERIOD_COLS = ["period_type", "period_label", "period_sort", "period_start", "period_end", "is_partial",
               "data_through", "breakdown"]


def test_period_total_row(spec):
    sql, params = build_period_query(spec, ["sales"], "week", ["2020-W10"])
    assert 'FROM "gold"."mart_demo_metrics_period"' in sql
    assert "period_type = ?" in sql and "period_label IN (?)" in sql and "breakdown = ?" in sql
    assert params == ["week", "2020-W10", "(All)"]
    assert '"sales_channel"' not in sql            # no dimension column on the total row


def test_period_ltd_ignores_labels_and_uses_ltd(spec):
    _, params = build_period_query(spec, ["sales"], "ltd")
    assert params == ["ltd", "LTD", "(All)"]


def test_period_week_needs_labels(spec):
    with pytest.raises(QueryError, match="list_periods"):
        build_period_query(spec, ["sales"], "week")


def test_period_breakdown_one_dimension_with_filter_and_synonym(spec):
    sql, params = build_period_query(spec, ["sales"], "ltd", None, "channel", {"sales_channel": ["online"]})
    assert params == ["ltd", "LTD", "sales_channel", "Online"]       # canonical value, bound
    assert '"sales_channel" IN (?)' in sql


def test_period_ratio_pulls_base_columns_only(spec):
    sql, _ = build_period_query(spec, ["online_share"], "ltd")
    assert '"online_sales"' in sql and '"sales"' in sql and "online_share" not in sql


def test_period_two_dimensions_refused_with_daily_advice(spec):
    with pytest.raises(QueryError, match="query_daily"):
        build_period_query(spec, ["sales"], "ltd", None, ["sales_channel", "index_group"])


def test_period_filter_needs_breakdown_and_must_match(spec):
    with pytest.raises(QueryError, match="needs breakdown"):
        build_period_query(spec, ["sales"], "ltd", None, None, {"sales_channel": ["Store"]})
    with pytest.raises(QueryError, match="breakdown dimension"):
        build_period_query(spec, ["sales"], "ltd", None, "index_group", {"sales_channel": ["Store"]})


def test_period_refuses_daily_only_metric(spec):
    with pytest.raises(QueryError, match="daily mart"):
        build_period_query(spec, ["lines"], "ltd")


def test_unknown_names_list_the_valid_ones(spec):
    with pytest.raises(QueryError, match="Available metrics: .*sales"):
        build_period_query(spec, ["revenue"], "ltd")
    with pytest.raises(QueryError, match="Valid dimensions: .*sales_channel"):
        build_period_query(spec, ["sales"], "ltd", None, "region")
    with pytest.raises(QueryError, match="Valid: .*ltd"):
        build_period_query(spec, ["sales"], "year", ["2020"])
    with pytest.raises(QueryError, match="Valid values: .*Store"):
        build_period_query(spec, ["sales"], "ltd", None, "sales_channel", {"sales_channel": ["Kiosk"]})


@pytest.mark.parametrize("evil", ["sales; DROP TABLE x", 'sales" FROM y --', "sales) UNION SELECT 1 --", "*"])
def test_injection_in_metric_or_dimension_is_rejected(spec, evil):
    with pytest.raises(QueryError):
        build_period_query(spec, [evil], "ltd")
    with pytest.raises(QueryError):
        build_period_query(spec, ["sales"], "ltd", None, evil)
    with pytest.raises(QueryError):
        build_daily_query(spec, ["sales"], "2020-03-01", "2020-03-02", "day", [evil])


def test_injection_in_values_is_bound_never_inlined(spec):
    evil = "x' OR 1=1; DROP TABLE t; --"
    sql, params = build_period_query(spec, ["sales"], "week", [evil], "product_group", {"product_group": [evil]})
    assert "DROP" not in sql and "1=1" not in sql
    assert params.count(evil) == 2                                   # label and filter value (no declared values)
    with pytest.raises(QueryError):                                  # declared values: unknown value rejected
        build_period_query(spec, ["sales"], "ltd", None, "sales_channel", {"sales_channel": [evil]})
    with pytest.raises(QueryError, match="ISO date"):
        build_daily_query(spec, ["sales"], evil, "2020-03-02")


def test_period_require_certified(spec):
    with pytest.raises(QueryError, match="certified"):
        build_period_query(spec, ["online_share"], "ltd", require_certified=True)
    build_period_query(spec, ["sales", "avg_item_price"], "ltd", require_certified=True)   # certified: fine


def test_deprecated_metric_always_refused(spec):
    spec.metrics["units"].status = "deprecated"
    with pytest.raises(QueryError, match="deprecated"):
        build_period_query(spec, ["units"], "ltd")


# ------------------------------------------------------------------------------------------ shaping
def _row(label="LTD", bd="(All)", dim=None, **v):
    base = ["ltd", label, 0, "2020-01-01", "2020-03-15", False, "2020-03-15", bd]
    return base + ([dim] if dim is not None else []) + [v["sales"], v["online_sales"], v["units"]]


def test_ratios_computed_from_same_row_and_percent_display(spec):
    cols = PERIOD_COLS + ["sales_channel", "sales", "online_sales", "units"]
    rows = [_row(bd="sales_channel", dim="Store", sales=70.0, online_sales=0.0, units=35),
            _row(bd="sales_channel", dim="Online", sales=30.0, online_sales=30.0, units=15)]
    out = shape_period_rows(spec, ["online_share", "avg_item_price", "sales"], cols, rows, "sales_channel")
    store, online = out
    assert online["metrics"]["online_share"] == 1.0 and online["display"]["online_share"] == "100.0%"
    assert store["metrics"]["online_share"] == 0.0
    assert store["metrics"]["avg_item_price"] == pytest.approx(2.0)
    assert online["metrics"]["avg_item_price"] == pytest.approx(2.0)
    assert "avg_item_price" not in store["display"]                  # only percent metrics carry display
    assert store["value"] == "Store" and store["breakdown"] == "sales_channel"
    # the 30% total comes from the total row's own parts, not from averaging the rows' shares
    total = shape_period_rows(spec, ["online_share"], PERIOD_COLS + ["sales", "online_sales", "units"],
                              [_row(sales=100.0, online_sales=30.0, units=50)])[0]
    assert total["metrics"]["online_share"] == pytest.approx(0.3) and total["value"] == "(All)"
    assert total["display"]["online_share"] == "30.0%"


def test_zero_denominator_gives_none(spec):
    cols = PERIOD_COLS + ["sales", "online_sales", "units"]
    out = shape_period_rows(spec, ["online_share"], cols, [_row(sales=0.0, online_sales=0.0, units=0)])
    assert out[0]["metrics"]["online_share"] is None and "display" not in out[0]


# ------------------------------------------------------------------------------------------ daily
def test_daily_week_grain_group_filter(spec):
    sql, params = build_daily_query(spec, ["sales", "units"], "2020-03-01", "2020-03-31", "week",
                                    ["channel", "index_group"], {"sales_channel": "Store"})
    assert "date_trunc('week'" in sql and 'FROM "gold"."mart_demo_metrics_daily"' in sql
    assert 'SUM("sales") AS "sales"' in sql and "GROUP BY 1, 2, 3" in sql
    assert '"date_day" BETWEEN ? AND ?' in sql and '"sales_channel" IN (?)' in sql
    assert [str(p) for p in params] == ["2020-03-01", "2020-03-31", "Store"]


def test_daily_day_grain_has_no_date_trunc(spec):
    sql, _ = build_daily_query(spec, ["sales"], "2020-03-01", "2020-03-02")
    assert "date_trunc" not in sql and "GROUP BY 1" in sql


def test_daily_refusals_are_actionable(spec):
    with pytest.raises(QueryError, match="non_additive.*query_metrics"):
        build_daily_query(spec, ["visits"], "2020-03-01", "2020-03-02")
    with pytest.raises(QueryError, match="period mart"):
        build_daily_query(spec, ["online_sales"], "2020-03-01", "2020-03-02")
    with pytest.raises(QueryError, match="ratio.*'sales'"):
        build_daily_query(spec, ["avg_item_price"], "2020-03-01", "2020-03-02")
    with pytest.raises(QueryError, match="not in the daily mart.*query_metrics"):
        build_daily_query(spec, ["sales"], "2020-03-01", "2020-03-02", "day", ["product_group"])
    with pytest.raises(QueryError, match="Valid: .*week"):
        build_daily_query(spec, ["sales"], "2020-03-01", "2020-03-02", "year")
    with pytest.raises(QueryError, match="after end_date"):
        build_daily_query(spec, ["sales"], "2020-03-05", "2020-03-02")
    build_daily_query(spec, ["lines"], "2020-03-01", "2020-03-02", require_certified=False)   # daily_only is fine
    with pytest.raises(QueryError, match="certified"):
        build_daily_query(spec, ["lines"], "2020-03-01", "2020-03-02", require_certified=True)


def test_shape_daily_rows(spec):
    out = shape_daily_rows(spec, ["sales"], ["sales_channel"], ["period_start", "sales_channel", "sales"],
                           [("2020-03-02", "Store", 10.123456)])
    assert out == [{"period_start": "2020-03-02", "sales_channel": "Store", "metrics": {"sales": 10.1235}}]
