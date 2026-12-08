"""Static checks of semantic/customer/metrics.yml and semantic/product/metrics.yml (no database)."""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "warehouse/dbt/target/manifest.json"
REQUIRED = {"kind", "label", "unit", "formula", "depends_on", "additivity", "grain", "owner", "status", "description"}
ADDITIVITY = {"additive", "non_additive", "ratio"}
DOMAINS = {
    "customer": {"dims": 4, "period": "mart_customer_metrics_period", "daily": "mart_customer_metrics_daily",
                 "models": "warehouse/dbt/models/gold/marts/customer/_customer__models.yml"},
    "product": {"dims": 5, "period": "mart_product_metrics_period", "daily": "mart_product_metrics_daily",
                "models": "warehouse/dbt/models/gold/marts/product/_product__models.yml"},
}
SPECS = {d: yaml.safe_load((ROOT / f"semantic/{d}/metrics.yml").read_text(encoding="utf-8")) for d in DOMAINS}
CASES = [(d, mid) for d, s in SPECS.items() for mid in s["metrics"]]


def _mart_columns(domain):
    doc = yaml.safe_load((ROOT / DOMAINS[domain]["models"]).read_text(encoding="utf-8"))
    cols = {m["name"]: {c["name"] for c in m["columns"]} for m in doc["models"]}
    return {"period": cols[DOMAINS[domain]["period"]], "daily": cols[DOMAINS[domain]["daily"]]}


def _model(nodes, schema, name):
    for n in nodes.values():
        if n["resource_type"] == "model" and n["name"] == name and n["schema"] == schema:
            return n
    return None


@pytest.mark.parametrize("domain", DOMAINS)
def test_top_level_keys(domain):
    spec = SPECS[domain]
    assert spec["domain"] == domain
    assert set(spec["tables"]) == {"period", "daily", "periods", "status"}
    assert len(spec["dimensions"]) == DOMAINS[domain]["dims"]
    assert spec["period_notes"].strip()


@pytest.mark.parametrize(("domain", "mid"), CASES)
def test_metric_required_keys(domain, mid):
    m = SPECS[domain]["metrics"][mid]
    assert not REQUIRED - m.keys(), f"{mid} missing {REQUIRED - m.keys()}"
    assert m["additivity"] in ADDITIVITY
    assert m["status"] in {"draft", "certified"}

    assert m["kind"] in {"period_base", "period_ratio"}
    assert m["depends_on"]
    if m["kind"] == "period_base":
        assert m["column"]
        assert m["additivity"] != "ratio"
    else:
        assert m["additivity"] == "ratio"
        assert "column" not in m and "daily_column" not in m


@pytest.mark.parametrize("domain", DOMAINS)
def test_ratio_parts_are_period_base(domain):
    metrics = SPECS[domain]["metrics"]
    for mid, m in metrics.items():
        if m["kind"] == "period_ratio":
            for part in (m["numerator"], m["denominator"]):
                assert part in metrics and metrics[part]["kind"] == "period_base", f"{mid}: {part}"
                assert not metrics[part].get("daily_only")


@pytest.mark.parametrize("domain", DOMAINS)
def test_additivity_matches_daily_column_and_additive_across(domain):
    spec = SPECS[domain]
    dims = set(spec["dimensions"])
    for mid, m in spec["metrics"].items():
        if m["additivity"] == "non_additive":
            assert "daily_column" not in m, mid
        if "daily_column" in m:
            assert m["additivity"] == "additive", mid
        if "additive_across" in m:
            assert m["additivity"] == "non_additive", mid
            assert set(m["additive_across"]) <= dims, mid


@pytest.mark.parametrize("domain", DOMAINS)
def test_percent_flag_matches_unit(domain):
    for mid, m in SPECS[domain]["metrics"].items():
        assert bool(m.get("percent")) == (m["unit"] == "%"), mid


@pytest.mark.parametrize("domain", DOMAINS)
def test_no_currency(domain):
    text = (ROOT / f"semantic/{domain}/metrics.yml").read_text(encoding="utf-8")
    assert not re.search(r"[€$£]|\b(EUR|USD|SEK)\b", text)
    for mid, m in SPECS[domain]["metrics"].items():
        if "sales" in mid or "price" in mid:
            assert "price index" in m["unit"] or m["unit"] == "%", mid


@pytest.mark.parametrize("domain", DOMAINS)
def test_rule_ids_exist(domain):
    rules = {r["id"] for r in yaml.safe_load((ROOT / "semantic/business_rules.yml").read_text(encoding="utf-8"))["rules"]}
    for m in SPECS[domain]["metrics"].values():
        for rid in re.findall(r"BR\d\d", m["description"]):
            assert rid in rules


@pytest.mark.parametrize("domain", DOMAINS)
def test_dimension_columns_exist_in_period_mart_yaml(domain):
    cols = _mart_columns(domain)
    for did, d in SPECS[domain]["dimensions"].items():
        assert d["column"] in cols["period"], did
        assert d["total_value"] == "(All)"
        assert d["synonyms"] and d["depends_on"]
        if d["in_daily_mart"]:
            assert d["column"] in cols["daily"], did
        else:
            assert d["column"] not in cols["daily"], did


@pytest.mark.parametrize("domain", DOMAINS)
def test_metric_columns_exist_in_marts_yaml(domain):
    cols = _mart_columns(domain)
    for mid, m in SPECS[domain]["metrics"].items():
        if m["kind"] == "period_base":
            assert m["column"] in cols["period"], mid
        if "daily_column" in m:
            assert m["daily_column"] in cols["daily"], mid


@pytest.mark.parametrize("domain", DOMAINS)
def test_extra_tables_exist_in_models_yaml(domain):
    doc = yaml.safe_load((ROOT / DOMAINS[domain]["models"]).read_text(encoding="utf-8"))
    models = {m["name"]: {c["name"] for c in m["columns"]} for m in doc["models"]}
    for extra in SPECS[domain]["extra_tables"].values():
        name = extra["table"].split(".")[1]
        assert set(extra["columns"]) == models[name], name


@pytest.mark.parametrize("domain", DOMAINS)
def test_depends_on_resolve_in_manifest(domain):
    if not MANIFEST.exists():
        pytest.skip("dbt manifest not built")
    nodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["nodes"]
    spec = SPECS[domain]
    refs = {r for m in spec["metrics"].values() for r in m["depends_on"]}
    refs |= {r for d in spec["dimensions"].values() for r in d["depends_on"]}
    for ref in refs:
        schema, table, col = ref.split(".")
        node = _model(nodes, schema, table)
        assert node, ref
        assert col in node["columns"], ref
        col_def = node["columns"][col]
        assert col_def.get("description") and col_def.get("meta", {}).get("business_name"), ref


def test_question_trees_use_known_ids():
    metrics = {m for s in SPECS.values() for m in s["metrics"]}
    dims = {d for s in SPECS.values() for d in s["dimensions"]}
    for name in ("why_new_customers_changed", "why_assortment_concentration_changed"):
        tree = yaml.safe_load((ROOT / f"semantic/question_trees/{name}.yml").read_text(encoding="utf-8"))
        assert tree["id"] == name and tree["root_metric"] in metrics
        assert all(b["by"] in dims for b in tree["branches"])


@pytest.mark.parametrize(("domain", "mid"), CASES)
def test_certified_metric_names_its_golden_questions(domain, mid):
    """Certification is written by QA with a comment `# certified <date> by golden questions <ids>` on the status line."""
    text = (ROOT / f"semantic/{domain}/metrics.yml").read_text(encoding="utf-8")
    block = re.search(rf"(?ms)^  {re.escape(mid)}:\n.*?^    status: (\w+)([^\n]*)", text)
    assert block, mid
    if block.group(1) == "certified":
        assert re.search(r"# certified \d{4}-\d{2}-\d{2} by golden questions gq_", block.group(2)), f"{mid}: certified without a golden-question comment"
