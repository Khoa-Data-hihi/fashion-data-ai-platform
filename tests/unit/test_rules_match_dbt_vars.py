"""semantic/business_rules.yml values must equal the dbt vars and seeds (no database, pyyaml only)."""

import csv
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RULES = {r["id"]: r for r in yaml.safe_load((ROOT / "semantic/business_rules.yml").read_text(encoding="utf-8"))["rules"]}
VARS = yaml.safe_load((ROOT / "warehouse/dbt/dbt_project.yml").read_text(encoding="utf-8"))["vars"]
EXISTING_TESTS = {p.stem for p in (ROOT / "warehouse/dbt/tests").rglob("*.sql")}

# rules whose singular test is not written yet (Phase 4 customer tests now exist)
PLANNED_TESTS: set[str] = set()

# (rule id, key in the rule's `value`, dbt var name)
SCALARS = [
    ("BR02", "days", "active_window_days"),
    ("BR03", "start_date", "new_customer_start_date"),
    ("BR03", "warmup_months", "warmup_months"),
    ("BR06", "week_start", "week_start"),
    ("BR08", "warmup_weeks", "launch_warmup_weeks"),
    ("BR09", "days", "lapsed_window_days"),
    ("BR10", "min_visits", "min_visits_for_repeat"),
    ("BR11", "both_min", "preferred_channel_both_min"),
    ("BR11", "both_max", "preferred_channel_both_max"),
    ("BR12", "share", "top_articles_share"),
]


@pytest.mark.parametrize(("rule", "key", "var"), SCALARS)
def test_rule_value_equals_var(rule, key, var):
    assert RULES[rule]["value"][key] == VARS[var], f"{rule}.{key} differs from dbt var {var}"


def test_enforced_by_var_names_exist():
    for rid, r in RULES.items():
        var = r["enforced_by"].get("dbt_var")
        assert var is None or var in VARS, f"{rid}: dbt_var {var} is not in dbt_project.yml vars"


def test_enforced_by_tests_exist_or_are_planned():
    for rid, r in RULES.items():
        name = r["enforced_by"].get("test")
        if name is None:
            continue
        assert name in EXISTING_TESTS or name in PLANNED_TESTS, f"{rid}: test {name} is neither existing nor PLANNED_TESTS"


def test_planned_tests_are_still_missing():
    assert not (PLANNED_TESTS & EXISTING_TESTS), "a planned test now exists: remove it from PLANNED_TESTS"


def _seed(name):
    with (ROOT / "warehouse/dbt/seeds/ref" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_br05_channel_map_equals_seed():
    seed = {int(r["sales_channel_id"]): r["sales_channel"] for r in _seed("ref_sales_channel.csv")}
    assert seed == {int(k): v for k, v in VARS["sales_channel_map"].items()}
    assert seed == {int(k): v for k, v in RULES["BR05"]["value"].items()}


def test_br07_age_bands_equal_seed_and_rule():
    bands = VARS["age_bands"]
    seed = sorted(_seed("ref_age_band.csv"), key=lambda r: int(r["sort_order"]))
    assert [b["label"] for b in bands] == [r["label"] for r in seed]
    for b, r in zip(bands, seed, strict=True):
        for k, col in (("min", "min_age"), ("max", "max_age")):
            assert b[k] == (int(r[col]) if r[col] != "" else None), f"{b['label']}.{k}"
    assert [b["label"] for b in bands] == RULES["BR07"]["value"]["bands"]
