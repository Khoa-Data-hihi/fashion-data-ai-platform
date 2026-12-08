"""Shared fixtures: a fake semantic spec (domain 'demo') and a tiny synthetic DuckDB with the 4-mart contract.
Synthetic numbers only; no H&M rows."""
from __future__ import annotations

import copy
from pathlib import Path

import duckdb
import pytest
from fdp_mcp.db import Database
from fdp_mcp.definitions import Manifest
from fdp_mcp.env import Settings
from fdp_mcp.registry import Registry, Rule, Term, spec_from_dict
from fdp_mcp.tools import Context

ROOT = Path(__file__).resolve().parents[1]

FAKE_SPEC = {
    "domain": "demo",
    "tables": {"period": "gold.mart_demo_metrics_period", "daily": "gold.mart_demo_metrics_daily",
               "periods": "gold.mart_demo_period", "status": "gold.mart_demo_data_status"},
    "period_notes": "Filter on breakdown.",
    "dimensions": {
        "sales_channel": {"column": "sales_channel", "label": "Channel", "total_value": "(All)", "synonyms": ["channel"],
                          "values": ["Store", "Online"], "depends_on": ["silver.tx.sales_channel"], "in_daily_mart": True},
        "index_group": {"column": "index_group", "label": "Index group", "total_value": "(All)",
                        "values": ["Ladies", "Men"], "depends_on": ["silver.art.index_group_name"], "in_daily_mart": True},
        "product_group": {"column": "product_group", "label": "Product group", "total_value": "(All)",
                          "depends_on": ["silver.art.product_group_name"], "in_daily_mart": False},
    },
    "metrics": {
        "sales": {"kind": "period_base", "column": "sales", "daily_column": "sales", "label": "Sales (price index)",
                  "unit": "price index", "formula": "SUM(price)", "depends_on": ["silver.tx.price"],
                  "additivity": "additive", "status": "certified", "description": "Gross sales."},
        "units": {"kind": "period_base", "column": "units", "daily_column": "units", "label": "Units", "unit": "units",
                  "formula": "COUNT(*)", "depends_on": ["silver.tx.article_id"], "additivity": "additive",
                  "status": "certified", "description": "Units."},
        "lines": {"kind": "period_base", "daily_only": True, "column": "lines", "daily_column": "lines",
                  "label": "Lines", "unit": "lines", "formula": "COUNT(*)", "depends_on": ["silver.tx.article_id"],
                  "additivity": "additive", "status": "draft", "description": "Lines (daily only)."},
        "visits": {"kind": "period_base", "column": "visits", "label": "Visits", "unit": "visits",
                   "formula": "COUNT(DISTINCT ...)", "depends_on": ["silver.tx.customer_id"],
                   "additivity": "non_additive", "status": "draft", "description": "Visits."},
        "online_sales": {"kind": "period_base", "column": "online_sales", "label": "Online sales (price index)",
                         "unit": "price index", "formula": "SUM(price) WHERE online",
                         "depends_on": ["silver.tx.price", "silver.tx.sales_channel"], "additivity": "additive",
                         "status": "draft", "description": "Online part of sales."},
        "avg_item_price": {"kind": "period_ratio", "numerator": "sales", "denominator": "units",
                           "label": "Average item price", "unit": "price index", "formula": "sales / units",
                           "depends_on": ["silver.tx.price"], "additivity": "ratio", "status": "certified",
                           "description": "Sales per unit."},
        "online_share": {"kind": "period_ratio", "numerator": "online_sales", "denominator": "sales", "percent": True,
                         "label": "Online share", "unit": "%", "formula": "online_sales / sales",
                         "depends_on": ["silver.tx.price", "silver.tx.sales_channel"], "additivity": "ratio",
                         "status": "draft", "description": "Online share."},
    },
}

# period mart rows: (type, label, sort, start, end, partial, through, breakdown, channel, index, product, sales, units, visits, online_sales)
_P = "'ltd','LTD',0,DATE '2020-01-01',DATE '2020-03-15',false,DATE '2020-03-15'"
_W = "'week','2020-W10',202010,DATE '2020-03-02',DATE '2020-03-08',false,DATE '2020-03-15'"
PERIOD_ROWS = [
    (_P, "'(All)','(All)','(All)','(All)'", "100.0, 50, 40, 30.0"),
    (_P, "'sales_channel','Store','(All)','(All)'", "70.0, 35, 28, 0.0"),
    (_P, "'sales_channel','Online','(All)','(All)'", "30.0, 15, 14, 30.0"),
    (_P, "'index_group','(All)','Ladies','(All)'", "60.0, 30, 25, 18.0"),
    (_P, "'index_group','(All)','Men','(All)'", "40.0, 20, 18, 12.0"),
    (_W, "'(All)','(All)','(All)','(All)'", "20.0, 10, 8, 5.0"),
    (_W, "'sales_channel','Store','(All)','(All)'", "15.0, 8, 6, 0.0"),
    (_W, "'sales_channel','Online','(All)','(All)'", "5.0, 2, 2, 5.0"),
]


def build_demo_db(path: Path, *, drop_column: str | None = None) -> Path:
    """Create a tiny synthetic warehouse. `drop_column` removes a metric column from the period mart (for tests)."""
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA gold")
    con.execute("""CREATE TABLE gold.mart_demo_metrics_period (period_type VARCHAR, period_label VARCHAR,
        period_sort INTEGER, period_start DATE, period_end DATE, is_partial BOOLEAN, data_through DATE,
        breakdown VARCHAR, sales_channel VARCHAR, index_group VARCHAR, product_group VARCHAR,
        sales DOUBLE, units BIGINT, visits BIGINT, online_sales DOUBLE)""")
    for head, dims, vals in PERIOD_ROWS:
        bd, ch, ix, pg = dims.split(",")
        con.execute(f"INSERT INTO gold.mart_demo_metrics_period VALUES ({head},{bd},{ch},{ix},{pg},{vals})")
    con.execute("""CREATE TABLE gold.mart_demo_metrics_daily (date_day DATE, sales_channel VARCHAR, index_group VARCHAR,
        sales DOUBLE, units BIGINT, lines BIGINT)""")
    con.execute("""INSERT INTO gold.mart_demo_metrics_daily VALUES
        (DATE '2020-03-02','Store','Ladies',10,5,5),(DATE '2020-03-02','Online','Ladies',2,1,1),
        (DATE '2020-03-03','Store','Men',5,3,3),(DATE '2020-03-09','Store','Ladies',7,4,4),
        (DATE '2020-03-10','Online','Men',3,1,1)""")
    con.execute("""CREATE TABLE gold.mart_demo_period AS SELECT period_type, period_label, period_sort, period_start,
        period_end, is_partial, data_through FROM gold.mart_demo_metrics_period WHERE breakdown = '(All)'""")
    con.execute("""CREATE TABLE gold.mart_demo_data_status AS SELECT 'transactions' AS source,
        DATE '2020-03-15' AS latest_at, 50::BIGINT AS row_count, DATE '2020-03-15' AS as_of_date""")
    if drop_column:
        con.execute(f"ALTER TABLE gold.mart_demo_metrics_period DROP COLUMN {drop_column}")
    con.close()
    return path


@pytest.fixture
def spec():
    return spec_from_dict(copy.deepcopy(FAKE_SPEC))


@pytest.fixture
def spec_dict():
    return copy.deepcopy(FAKE_SPEC)


@pytest.fixture
def demo_db(tmp_path) -> Path:
    return build_demo_db(tmp_path / "demo.duckdb")


FAKE_MANIFEST_NODES = [
    {"schema": "silver", "name": "tx", "description": "Transactions.", "columns": {
        "price": {"description": "Scaled price.", "data_type": "double", "meta": {"unit": "price index"}},
        "article_id": {"description": "Article.", "data_type": "varchar", "meta": {}},
        "customer_id": {"description": "Customer.", "data_type": "varchar", "meta": {}},
        "sales_channel": {"description": "Channel.", "data_type": "varchar", "meta": {"caveat": "BR05"}}}},
    {"schema": "silver", "name": "art", "description": "Articles.", "columns": {
        "index_group_name": {"description": "Index group.", "data_type": "varchar", "meta": {}},
        "product_group_name": {"description": "Product group.", "data_type": "varchar", "meta": {}}}},
]

FAKE_RULES = {
    "BR01": Rule("BR01", "Sales definition", "Gross sales in price index.", {"net_sales_available": False},
                 used_by=["sales"], status="approved"),
    "BR05": Rule("BR05", "Channel mapping", "1 is Store, 2 is Online.", {"1": "Store", "2": "Online"},
                 used_by=["online_sales", "online_share", "sales"], status="approved", confirmed=False,
                 confirm_with="profiling"),
}


@pytest.fixture
def ctx(spec, demo_db, tmp_path):
    settings = Settings(repo_root=tmp_path, target="sample", duckdb_path=demo_db, max_rows=300, require_certified=True)
    reg = Registry(specs={"demo": spec}, rules=dict(FAKE_RULES),
                   terms={"t": Term("t", "Sales", "d", metrics_using=["sales"], rule_refs=["BR01"])})
    return Context(settings, reg, Database(demo_db, 300, 5), Manifest.from_nodes(copy.deepcopy(FAKE_MANIFEST_NODES)))
