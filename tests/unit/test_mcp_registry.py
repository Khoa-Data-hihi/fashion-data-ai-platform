"""validate_spec / validate_db / manifest / rules-vs-vars (fake spec, tmp DuckDB)."""
import copy
import re

import duckdb
import pytest
from conftest import FAKE_MANIFEST_NODES, FAKE_RULES, build_demo_db
from fdp_mcp import registry as R
from fdp_mcp.definitions import Manifest


def mutate(spec_dict, fn):
    d = copy.deepcopy(spec_dict)
    fn(d)
    return R.validate_spec(R.spec_from_dict(d))


def test_fake_spec_is_valid(spec):
    rep = R.validate_spec(spec)
    assert rep.ok, rep.errors


@pytest.mark.parametrize("fn, text", [
    (lambda d: d["metrics"]["sales"].pop("formula"), "'formula'"),
    (lambda d: d["metrics"]["sales"].update(depends_on=[]), "'depends_on'"),
    (lambda d: d["metrics"]["sales"].update(depends_on=["price"]), "schema.table.column"),
    (lambda d: d["metrics"]["sales"].update(status="final"), "status must be"),
    (lambda d: d["metrics"]["sales"].update(additivity="sometimes"), "additivity must be"),
    (lambda d: d["metrics"]["visits"].update(daily_column="visits"), "non_additive.*daily_column"),
    (lambda d: d["metrics"]["avg_item_price"].update(numerator="nope"), "numerator 'nope'"),
    (lambda d: d["metrics"]["avg_item_price"].update(denominator="online_share"), "must be a period_base"),
    (lambda d: d["metrics"]["avg_item_price"].update(denominator="lines"), "daily_only"),
    (lambda d: d["metrics"]["avg_item_price"].update(column="x"), "never stored"),
    (lambda d: d["metrics"]["avg_item_price"].update(additivity="additive"), "must have additivity 'ratio'"),
    (lambda d: d["metrics"]["sales"].update(description="Sales in €"), "currency symbol"),
    (lambda d: d["metrics"]["sales"].update(unit="$"), "currency symbol"),
    (lambda d: d["metrics"]["units"].update(column="sales"), "already used"),
    (lambda d: d["dimensions"]["index_group"].update(column="sales_channel"), "used by both"),
    (lambda d: d["dimensions"]["index_group"].update(column="period_label"), "reserved"),
    (lambda d: d["dimensions"]["index_group"].update(total_value="ALL"), "total_value"),
    (lambda d: d["tables"].pop("status"), "tables.status"),
    (lambda d: d["tables"].update(period="gold.x; DROP"), "valid"),
    (lambda d: d["metrics"]["lines"].pop("daily_column"), "daily_only needs"),
])
def test_validate_spec_failures(spec_dict, fn, text):
    rep = mutate(spec_dict, fn)
    assert any(re.search(text, e) for e in rep.errors), rep.errors


def test_question_trees_and_rule_refs(spec):
    reg = R.Registry(
        specs={"demo": spec}, rules=dict(FAKE_RULES),
        terms={"t": R.Term("t", "T", "d", metrics_using=["sales", "future_metric"], rule_refs=["BR99"])},
        trees={"ok": R.QuestionTree("ok", "q", "sales", ["units"], [{"by": "sales_channel"}]),
               "bad": R.QuestionTree("bad", "q", "ghost", ["units"], [{"by": "region"}])})
    rep = R.validate_spec(spec, reg)
    assert any("unknown metric 'ghost'" in e for e in rep.errors)
    assert any("unknown dimension 'region'" in e for e in rep.errors)
    assert any("unknown rule 'BR99'" in e for e in rep.errors)
    assert not any("'ok'" in e for e in rep.errors)


def test_planned_domain_metrics_only_warn(spec):
    reg = R.Registry(specs={"demo": spec},
                     rules={"BR02": R.Rule("BR02", "n", "r", {}, used_by=["sales", "repeat_rate"])})
    rep = R.validate_spec(spec, reg)
    assert rep.ok and any("repeat_rate" in w and "BR02" in w for w in rep.warnings)


def test_validate_db_ok(spec, demo_db):
    rep = R.validate_db(spec, duckdb.connect(str(demo_db), read_only=True))
    assert rep.ok, rep.errors


def test_validate_db_detects_missing_metric_column(spec, tmp_path):
    con = duckdb.connect(str(build_demo_db(tmp_path / "bad.duckdb", drop_column="online_sales")), read_only=True)
    rep = R.validate_db(spec, con)
    assert any("online_sales" in e and "missing in gold.mart_demo_metrics_period" in e for e in rep.errors)


def test_validate_db_detects_missing_table_and_daily_column(spec, tmp_path):
    p = build_demo_db(tmp_path / "t.duckdb")
    con = duckdb.connect(str(p))
    con.execute("DROP TABLE gold.mart_demo_data_status")
    con.execute("ALTER TABLE gold.mart_demo_metrics_daily DROP COLUMN units")
    con.close()
    rep = R.validate_db(spec, duckdb.connect(str(p), read_only=True))
    assert any("data_status" in e and "does not exist" in e for e in rep.errors)
    assert any("daily_column 'units'" in e for e in rep.errors)


def test_validate_db_skips_daily_only_in_period_and_non_daily_dims_in_daily(spec, demo_db):
    # 'lines' is absent from the period mart and 'product_group' from the daily mart: both are legitimate
    con = duckdb.connect(str(demo_db), read_only=True)
    cols = {r[0] for r in con.execute("select column_name from information_schema.columns where table_name = "
                                      "'mart_demo_metrics_period'").fetchall()}
    assert "lines" not in cols
    assert R.validate_db(spec, con).ok
    spec.dimensions["product_group"].in_daily_mart = True        # now it must exist in the daily mart
    assert any("product_group" in e for e in R.validate_db(spec, con).errors)


def test_definitions_check(spec):
    man = Manifest.from_nodes(copy.deepcopy(FAKE_MANIFEST_NODES))
    assert R.validate_definitions(spec, man).ok
    man.nodes[("silver", "tx")]["columns"]["price"]["description"] = ""
    rep = R.validate_definitions(spec, man)
    assert any("silver.tx.price" in e for e in rep.errors)
    missing = R.validate_definitions(spec, None)
    assert missing.ok and missing.warnings and "NOT checked" in missing.warnings[0]


GOOD_VARS = {"active_window_days": 90, "new_customer_start_date": "2019-03-01", "warmup_months": 6,
             "sales_channel_map": {1: "Store", 2: "Online"}, "week_start": "monday",
             "age_bands": [{"label": "<25"}, {"label": "25-34"}], "launch_warmup_weeks": 8,
             "lapsed_window_days": 180, "min_visits_for_repeat": 2,
             "preferred_channel_both_min": 0.4, "preferred_channel_both_max": 0.6, "top_articles_share": 0.01}


def _rules():
    def mk(i, v):
        return R.Rule(i, i, "r", v)
    return {"BR02": mk("BR02", {"days": 90}), "BR03": mk("BR03", {"start_date": "2019-03-01", "warmup_months": 6}),
            "BR05": mk("BR05", {1: "Store", 2: "Online"}), "BR06": mk("BR06", {"week_start": "monday"}),
            "BR07": mk("BR07", {"bands": ["<25", "25-34"]}), "BR08": mk("BR08", {"warmup_weeks": 8}),
            "BR09": mk("BR09", {"days": 180}), "BR10": mk("BR10", {"min_visits": 2}),
            "BR11": mk("BR11", {"both_min": 0.4, "both_max": 0.6}), "BR12": mk("BR12", {"share": 0.01})}


def test_rules_match_vars():
    assert R.validate_rules_vs_vars(_rules(), GOOD_VARS).ok


@pytest.mark.parametrize("var, bad, rule", [
    ("active_window_days", 30, "BR02"), ("warmup_months", 3, "BR03"),
    ("new_customer_start_date", "2019-04-01", "BR03"),
    ("sales_channel_map", {1: "Online", 2: "Store"}, "BR05"), ("week_start", "sunday", "BR06"),
    ("age_bands", [{"label": "<25"}], "BR07"), ("launch_warmup_weeks", 4, "BR08"),
    ("lapsed_window_days", 90, "BR09"), ("min_visits_for_repeat", 3, "BR10"),
    ("preferred_channel_both_min", 0.3, "BR11"), ("top_articles_share", 0.05, "BR12")])
def test_rules_vs_vars_mismatch_fails(var, bad, rule):
    rep = R.validate_rules_vs_vars(_rules(), {**GOOD_VARS, var: bad})
    assert any(e.startswith(rule) and "differs" in e for e in rep.errors), rep.errors


def test_rules_missing_rule_or_var():
    rules = _rules()
    rules.pop("BR09")
    assert any("BR09 is missing" in e for e in R.validate_rules_vs_vars(rules, GOOD_VARS).errors)
    vars_ = dict(GOOD_VARS)
    vars_.pop("lapsed_window_days")
    assert any("lapsed_window_days" in e for e in R.validate_rules_vs_vars(_rules(), vars_).errors)


def test_loaders_tolerate_broken_question_tree(tmp_path):
    (tmp_path / "bad.yml").write_text("id: x\nbranches:\n  - {by: a, question: Why?}\n", encoding="utf-8")
    errors: list[str] = []
    assert R.load_trees(tmp_path, errors) == {} and errors
    with pytest.raises(R.SpecError):
        R.load_trees(tmp_path)
