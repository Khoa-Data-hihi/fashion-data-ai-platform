"""Static checks of semantic/sales/metrics.yml (no database)."""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "semantic/sales/metrics.yml").read_text(encoding="utf-8"))
MANIFEST = ROOT / "warehouse/dbt/target/manifest.json"
METRICS = SPEC["metrics"]
REQUIRED = {"kind", "label", "unit", "formula", "depends_on", "additivity", "grain", "owner", "status", "description"}
ADDITIVITY = {"additive", "non_additive", "ratio"}


def _nodes():
    if not MANIFEST.exists():
        pytest.skip("dbt manifest not built")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["nodes"]


def _model(nodes, qualified):
    schema, name = qualified.split(".", 1)
    for n in nodes.values():
        if n["resource_type"] == "model" and n["name"] == name and n["schema"] == schema:
            return n
    return None


def test_top_level_keys():
    assert SPEC["domain"] == "sales"
    assert set(SPEC["tables"]) == {"period", "daily", "periods", "status"}
    assert len(SPEC["dimensions"]) == 8
    assert SPEC["period_notes"].strip()


@pytest.mark.parametrize("mid", METRICS)
def test_metric_required_keys(mid):
    m = METRICS[mid]
    assert not REQUIRED - m.keys(), f"{mid} missing {REQUIRED - m.keys()}"
    assert m["additivity"] in ADDITIVITY
    assert m["status"] in {"draft", "certified", "deprecated"}
    assert m["kind"] in {"period_base", "period_ratio"}
    assert m["depends_on"]
    if m["kind"] == "period_base":
        assert m["column"]
        assert m["additivity"] != "ratio"
    else:
        assert m["additivity"] == "ratio"
        assert "column" not in m and "daily_column" not in m


def test_ratio_parts_are_period_base():
    for mid, m in METRICS.items():
        if m["kind"] == "period_ratio":
            for part in (m["numerator"], m["denominator"]):
                assert part in METRICS and METRICS[part]["kind"] == "period_base", f"{mid}: {part}"


def test_non_additive_has_no_daily_column():
    for mid, m in METRICS.items():
        if m["additivity"] == "non_additive":
            assert "daily_column" not in m, mid
        if "daily_column" in m:
            assert m["additivity"] == "additive", mid


def test_percent_flag_matches_unit():
    for mid, m in METRICS.items():
        assert bool(m.get("percent")) == (m["unit"] == "%"), mid


def test_no_currency():
    assert not re.search(r"[€$£]|\b(EUR|USD|SEK)\b", (ROOT / "semantic/sales/metrics.yml").read_text(encoding="utf-8"))
    for mid, m in METRICS.items():
        if "sales" in mid or "price" in mid:
            assert "price index" in m["unit"] or m["unit"] == "%", mid


def test_rule_ids_in_description_exist():
    rules = {r["id"] for r in yaml.safe_load((ROOT / "semantic/business_rules.yml").read_text(encoding="utf-8"))["rules"]}
    for m in METRICS.values():
        for rid in re.findall(r"BR\d\d", m["description"]):
            assert rid in rules


def test_metric_ids_in_glossary_are_defined():
    terms = yaml.safe_load((ROOT / "semantic/glossary.yml").read_text(encoding="utf-8"))["terms"]
    used = {x for t in terms for x in t["metrics_using"]}
    known = set(METRICS)
    for domain in ("customer", "product", "reco"):
        known |= set(yaml.safe_load((ROOT / f"semantic/{domain}/metrics.yml").read_text(encoding="utf-8"))["metrics"])
    planned_elsewhere = {"launch_week_sales"}
    assert not {u for u in used - planned_elsewhere if u not in known}


def test_dimension_columns_exist_in_period_mart_yaml():
    nodes = _mart_columns()
    for did, d in SPEC["dimensions"].items():
        assert d["column"] in nodes["period"], did
        assert d["total_value"] == "(All)"
        assert d["synonyms"] and d["depends_on"]
        if d["in_daily_mart"]:
            assert d["column"] in nodes["daily"], did


def _mart_columns():
    doc = yaml.safe_load((ROOT / "warehouse/dbt/models/gold/marts/sales/_sales__models.yml").read_text(encoding="utf-8"))
    cols = {m["name"]: {c["name"] for c in m["columns"]} for m in doc["models"]}
    return {"period": cols["mart_sales_metrics_period"], "daily": cols["mart_sales_metrics_daily"]}


def test_metric_columns_exist_in_marts_yaml():
    cols = _mart_columns()
    for mid, m in METRICS.items():
        if m["kind"] == "period_base":
            assert m["column"] in cols["period"] or m["column"] in cols["daily"], mid
        if "daily_column" in m:
            assert m["daily_column"] in cols["daily"], mid


def test_depends_on_resolve_in_manifest():
    nodes = _nodes()
    refs = {r for m in METRICS.values() for r in m["depends_on"]}
    refs |= {r for d in SPEC["dimensions"].values() for r in d["depends_on"]}
    for ref in refs:
        schema, table, col = ref.split(".")
        node = _model(nodes, f"{schema}.{table}")
        assert node, ref
        assert col in node["columns"], ref
        col_def = node["columns"][col]
        assert col_def.get("description") and col_def.get("meta", {}).get("business_name"), ref


def test_columns_resolve_in_manifest():
    nodes = _nodes()
    period = _model(nodes, "gold.mart_sales_metrics_period")["columns"]
    daily = _model(nodes, "gold.mart_sales_metrics_daily")["columns"]
    for mid, m in METRICS.items():
        if m["kind"] == "period_base":
            assert m["column"] in period or m["column"] in daily, mid
        if "daily_column" in m:
            assert m["daily_column"] in daily, mid
