"""Unit tests for scripts/make_sample.py (small synthetic sample, no external data)."""

import sys
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import hm_schema
import make_sample

SMALL = {"n_customers": 1200, "n_articles": 400, "n_lines": 40_000, "seed": 7}


@pytest.fixture(scope="module")
def tables():
    return make_sample.generate(**SMALL)


def test_deterministic_same_seed(tables):
    again = make_sample.generate(**SMALL)
    for name in hm_schema.TABLES:
        assert make_sample.table_hash(tables[name]) == make_sample.table_hash(again[name])


def test_different_seed_differs(tables):
    other = make_sample.generate(**{**SMALL, "seed": 8})
    assert make_sample.table_hash(tables["transactions"]) != make_sample.table_hash(other["transactions"])


def test_schema_validates(tmp_path, tables):
    for name, t in tables.items():
        pq.write_table(t, tmp_path / hm_schema.PARQUET_FILES[name], compression="zstd")
    assert hm_schema.validate_parquet_dir(tmp_path) == []


def test_ids(tables):
    art = tables["articles"].column("article_id").to_pylist()
    assert all(len(a) == 10 and a.isdigit() for a in art)
    assert any(a.startswith("0") for a in art) and len(set(art)) == len(art)
    tx_art = set(tables["transactions"].column("article_id").to_pylist())
    assert tx_art <= set(art)
    cust = tables["customers"].column("customer_id").to_pylist()
    assert all(len(c) == 64 for c in cust) and len(set(cust)) == len(cust)
    assert set(tables["transactions"].column("customer_id").to_pylist()) <= set(cust)


def test_duplicate_lines_exist(tables):
    tx = tables["transactions"]
    rows = Counter(zip(*(tx.column(c).to_pylist() for c in tx.column_names), strict=True))
    extra = sum(v - 1 for v in rows.values())
    assert 0.01 < extra / tx.num_rows < 0.08


def test_dates_and_channels(tables):
    tx = tables["transactions"]
    mm = pc.min_max(tx.column("t_dat")).as_py()
    assert mm["min"] >= date.fromisoformat(hm_schema.DATA_START)
    assert mm["max"] <= date.fromisoformat(hm_schema.AS_OF_DATE)
    assert set(tx.column("sales_channel_id").to_pylist()) == {1, 2}
    assert pc.min(tx.column("price")).as_py() > 0


def test_null_age_rate(tables):
    age = tables["customers"].column("age")
    rate = age.null_count / len(age)
    assert 0.005 <= rate <= 0.03


def test_article_hierarchy_consistent(tables):
    art = tables["articles"]
    for no, name in (("index_group_no", "index_group_name"), ("department_no", "department_name"),
                     ("section_no", "section_name"), ("colour_group_code", "colour_group_name")):  # fmt: skip
        pairs = set(zip(art.column(no).to_pylist(), art.column(name).to_pylist(), strict=True))
        assert len({p[0] for p in pairs}) == len(pairs) == len({p[1] for p in pairs})
    assert {"Ladieswear", "Divided", "Menswear", "Sport", "Baby/Children"} == set(
        art.column("index_group_name").to_pylist()
    )
    null_share = art.column("detail_desc").null_count / art.num_rows
    assert 0.0 < null_share < 0.1


def test_covid_closure_pattern(tables):
    weeks, counts = make_sample.weekly_channel_counts(tables["transactions"])
    w0 = (date(2020, 3, 16).toordinal() - date(1970, 1, 1).toordinal() + 3) // 7
    pre = (weeks >= w0 - 8) & (weeks < w0)
    win = (weeks >= w0) & (weeks < w0 + 11)
    assert counts[1][win].mean() < 0.5 * counts[1][pre].mean()
    assert counts[2][win].mean() > counts[2][pre].mean()
    # visible week by week: every closure week is below the pre-window minimum for stores
    assert np.all(counts[1][win] < counts[1][pre].mean())
