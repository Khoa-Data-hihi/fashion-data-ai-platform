"""Static checks of semantic/reco/metrics.yml, its glossary terms and question tree (no database)."""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "warehouse/dbt/target/manifest.json"
SPEC = yaml.safe_load((ROOT / "semantic/reco/metrics.yml").read_text(encoding="utf-8"))
REQUIRED = {"kind", "label", "unit", "formula", "depends_on", "additivity", "grain", "owner", "status", "description"}
MODELS = yaml.safe_load((ROOT / "warehouse/dbt/models/gold/marts/reco/_reco__models.yml").read_text(encoding="utf-8"))["models"]
COLS = {m["name"]: {c["name"]: c for c in m["columns"]} for m in MODELS}
PERIOD = COLS["mart_reco_metrics_period"]


def test_top_level_keys_no_daily_table():
    assert SPEC["domain"] == "reco"
    assert set(SPEC["tables"]) == {"period", "periods", "status"}  # no daily mart in the reco domain
    assert "daily" in SPEC["period_notes"].lower() or "no daily" in SPEC["period_notes"].lower()
    assert set(SPEC["dimensions"]) == {"model", "age_band", "activity_level", "customer_type"}
    for key, table in SPEC["tables"].items():
        assert table.split(".")[1] in COLS, key


@pytest.mark.parametrize("mid", SPEC["metrics"])
def test_metric_required_keys(mid):
    m = SPEC["metrics"][mid]
    assert not REQUIRED - m.keys()
    assert m["kind"] == "period_base" and m["additivity"] == "non_additive"
    assert m["status"] in {"draft", "certified"}   # certified 2026-12-07 by the golden questions in evals/reco/ (Phase 5)
    assert "daily_column" not in m
    assert m["column"] in PERIOD, mid
    assert "SYNTHETIC" in m["description"] or mid == "customers_evaluated" or "Synthetic" in m["description"]


def test_dimension_columns_exist_in_period_mart():
    for did, d in SPEC["dimensions"].items():
        assert d["column"] in PERIOD, did
        assert d["total_value"] == "(All)" and d["synonyms"] and d["depends_on"]
        assert d["in_daily_mart"] is False
        allowed = PERIOD[d["column"]]["meta"].get("allowed_values")
        assert set(d["values"]) <= {str(v) for v in allowed}, did


def test_additive_across_only_dimensions_not_model():
    dims = set(SPEC["dimensions"])
    for mid, m in SPEC["metrics"].items():
        across = set(m.get("additive_across", []))
        assert across <= dims - {"model"}, mid


def test_no_currency():
    text = (ROOT / "semantic/reco/metrics.yml").read_text(encoding="utf-8")
    assert not re.search(r"[€$£]|\b(EUR|USD|SEK)\b", text)


def test_rule_ids_exist():
    rules = {r["id"] for r in yaml.safe_load((ROOT / "semantic/business_rules.yml").read_text(encoding="utf-8"))["rules"]}
    text = (ROOT / "semantic/reco/metrics.yml").read_text(encoding="utf-8")
    assert set(re.findall(r"BR\d\d", text)) <= rules


def test_depends_on_name_documented_mart_columns():
    refs = {r for m in SPEC["metrics"].values() for r in m["depends_on"]}
    refs |= {r for d in SPEC["dimensions"].values() for r in d["depends_on"]}
    for ref in refs:
        schema, table, col = ref.split(".")
        assert schema == "gold" and col in COLS[table], ref
        assert COLS[table][col]["description"] and COLS[table][col]["meta"]["business_name"], ref


def test_depends_on_resolve_in_manifest():
    if not MANIFEST.exists():
        pytest.skip("dbt manifest not built")
    nodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["nodes"]
    refs = {r for m in SPEC["metrics"].values() for r in m["depends_on"]}
    refs |= {r for d in SPEC["dimensions"].values() for r in d["depends_on"]}
    for ref in refs:
        schema, table, col = ref.split(".")
        node = next((n for n in nodes.values()
                     if n["resource_type"] == "model" and n["name"] == table and n["schema"] == schema), None)
        assert node and col in node["columns"], ref
        assert node["columns"][col].get("description"), ref


def test_glossary_terms_reference_reco_metrics_and_rules():
    gl = yaml.safe_load((ROOT / "semantic/glossary.yml").read_text(encoding="utf-8"))["terms"]
    ids = {t["id"] for t in gl}
    assert {"recall_at_12", "coverage", "repurchase_share", "activity_level", "customer_type_reco", "lift_vs_popularity",
            "baseline_recommender", "validation_window", "serving_run"} <= ids
    rules = {r["id"] for r in yaml.safe_load((ROOT / "semantic/business_rules.yml").read_text(encoding="utf-8"))["rules"]}
    for t in gl:
        assert set(t["rule_refs"]) <= rules, t["id"]
        if t["id"] in {"recall_at_12", "coverage", "lift_vs_popularity", "repurchase_share"}:
            assert set(t["metrics_using"]) <= set(SPEC["metrics"]), t["id"]


def test_question_tree_uses_known_ids():
    tree = yaml.safe_load((ROOT / "semantic/question_trees/where_reco_underperforms.yml").read_text(encoding="utf-8"))
    assert tree["id"] == "where_reco_underperforms" and tree["root_metric"] in SPEC["metrics"]
    assert [b["by"] for b in tree["branches"]] == ["age_band", "activity_level", "customer_type"]
    assert {b["by"] for b in tree["branches"]} <= set(SPEC["dimensions"]) and tree["stop_when"]
