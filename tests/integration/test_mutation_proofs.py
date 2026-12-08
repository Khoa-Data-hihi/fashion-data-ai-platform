"""Mutation proofs: a golden question must be able to FAIL.

Each case breaks something in a TEMP copy (a copy of semantic/ with one `column:` changed) or in memory (a pytest plugin
that scales the RCA shares), runs the golden runner in a subprocess against that and checks that exactly the questions
that depend on the mutated thing fail. The real files are never touched.
Needs the warehouse (read-only). Takes a few seconds per case.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

ROOT = SETTINGS.repo_root
RUNNER = ROOT / "tests" / "integration" / "test_golden_questions.py"


def set_column(text: str, block: str, new_column: str) -> str:
    new, n = re.subn(rf"(?ms)(^  {re.escape(block)}:\n.*?^    column: )\w+", rf"\g<1>{new_column}", text, count=1)
    assert n == 1, f"block {block} not found"
    return new


def run_goldens(tmp_path: Path, *, semantic_edit: tuple[str, str, str] | None = None, plugin: str | None = None) -> set[str]:
    """Run the golden runner in a subprocess and return the failing ids `domain::id`."""
    env = dict(os.environ)
    cmd = [sys.executable, "-m", "pytest", str(RUNNER), "-q", "-p", "no:cacheprovider", f"--junitxml={tmp_path / 'r.xml'}"]
    if semantic_edit:
        domain, block, column = semantic_edit
        sem = tmp_path / "semantic"
        shutil.copytree(ROOT / "semantic", sem)
        f = sem / domain / "metrics.yml"
        f.write_text(set_column(f.read_text(encoding="utf-8"), block, column), encoding="utf-8")
        env["FDP_SEMANTIC_DIR"] = str(sem)
    if plugin:
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "tests" / "integration"), env.get("PYTHONPATH", "")])
        cmd += ["-p", plugin]
    subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    failed = set()
    for tc in ET.parse(tmp_path / "r.xml").getroot().iter("testcase"):
        if any(c.tag in ("failure", "error") for c in tc):
            m = re.search(r"\[(.+)\]$", tc.get("name"))
            failed.add(m.group(1) if m else tc.get("name"))
    return failed


def naming(metrics: set[str], domain: str) -> set[str]:
    """Ids of golden questions of `domain` (any file) whose args name one of `metrics`."""
    out = set()
    for f in (ROOT / "evals").glob("*/golden_questions.yml"):
        for q in yaml.safe_load(f.read_text(encoding="utf-8"))["questions"]:
            a = q.get("args") or {}
            named = set(a.get("metrics") or []) | ({a["metric"]} if a.get("metric") else set())
            if (a.get("domain") == domain or f.parent.name == domain) and metrics & named:
                out.add(f"{f.parent.name}::{q['id']}")
    return out


def test_mutation_customer_metric_column(tmp_path):
    """repeat_customers read from the store_only_customers column: repeat questions fail, nothing else."""
    failed = run_goldens(tmp_path, semantic_edit=("customer", "repeat_customers", "store_only_customers"))
    depends = naming({"repeat_customers", "repeat_rate"}, "customer")
    assert failed, "mutation survived: no golden question failed"
    assert failed <= depends, f"questions that do not use repeat_* failed: {sorted(failed - depends)}"
    assert {"customer::gq_customer_all_ltd_total", "customer::gq_customer_repeat_rate_is_repeat_over_active",
            "customer::gq_customer_br10_repeat_threshold"} <= failed


def test_mutation_customer_dimension_column(tmp_path):
    """The age_band dimension column swapped for club_member_status: the age_band breakdowns fail."""
    failed = run_goldens(tmp_path, semantic_edit=("customer", "age_band", "club_member_status"))
    assert {f"customer::gq_customer_by_age_band_{k}" for k in ("ltd", "wk10", "wk16", "m202004")} <= failed, sorted(failed)
    assert "analytics::gq_breakdown_customer_active_by_age_band_w16" in failed
    assert not {i for i in failed if i.startswith("product::") or "::gq_customer_by_fashion" in i or "::gq_customer_all_" in i},         "a mutation of the age_band dimension must not break product questions or the total rows"


def test_mutation_product_metric_column(tmp_path):
    """top1pct_sales read from the sales column (concentration becomes 100%): the top-1% questions fail."""
    failed = run_goldens(tmp_path, semantic_edit=("product", "top1pct_sales", "sales"))
    depends = naming({"top1pct_sales", "top1pct_concentration"}, "product")
    assert failed, "mutation survived: no golden question failed"
    assert failed <= depends, f"questions that do not use top1pct_*: {sorted(failed - depends)}"
    assert {"product::gq_product_all_ltd_total", "product::gq_product_top1pct_tie_rule_exact_boundary_wk10_product_type"} <= failed


def test_mutation_product_dimension_column(tmp_path):
    failed = run_goldens(tmp_path, semantic_edit=("product", "colour_group", "department"))
    assert {f"product::gq_product_by_colour_group_{k}" for k in ("ltd", "wk10", "wk16", "m202004")} <= failed, sorted(failed)
    assert not {i for i in failed if i.startswith("customer::") or "::gq_product_all_" in i}, "totals and customer questions must not break"


def test_mutation_rca_additive_shares_scaled_by_1_01(tmp_path):
    """In-memory: additive RCA shares x 1.01 (they no longer sum to 1): the additive RCA goldens fail."""
    failed = run_goldens(tmp_path, plugin="mutation_rca_scale")
    rca = {i for i in failed if i.startswith("analytics::")}
    assert "analytics::gq_rca_additive_store_vs_online_w10_w14" in rca, sorted(failed)
    assert "analytics::gq_rca_additive_index_group_w10_w14" in rca
    assert not {i for i in failed if not i.startswith("analytics::")}, "only the analytics goldens may fail"


def test_mutation_reco_metric_column(tmp_path):
    """Phase 5: reco map_at_12 read from the recall_at_12 column (temp semantic copy): the MAP goldens fail, the others do not."""
    failed = run_goldens(tmp_path, semantic_edit=("reco", "map_at_12", "recall_at_12"))
    depends = naming({"map_at_12"}, "reco")
    a10 = {i for i in {f"reco_tools::{q['id']}" for q in _questions("reco_tools")} if "::gq_recotools_a10_" in i}   # A10 reads the metric column too
    assert failed, "mutation survived: no golden question failed"
    assert failed <= depends | a10, f"questions that do not depend on map_at_12 failed: {sorted(failed - depends - a10)}"
    assert {"reco::gq_reco_popularity_overall", "reco::gq_reco_blend_by_age_band", "reco::gq_reco_repurchase_by_activity_level",
            "reco::gq_reco_consistency_mart_equals_reco_eval_overall"} <= failed, sorted(failed)
    assert not {i for i in failed if i.startswith(("sales::", "customer::", "product::", "analytics::"))}


def _questions(domain: str) -> list[dict]:
    return yaml.safe_load((ROOT / "evals" / domain / "golden_questions.yml").read_text(encoding="utf-8"))["questions"]


def test_mutation_profile_lines_off_by_one(tmp_path):
    """Phase 5: get_customer_profile reports lines + 1 (in-memory plugin): the profile goldens that check lines fail."""
    failed = run_goldens(tmp_path, plugin="mutation_profile_lines")
    profile_ids = {f"reco_tools::{q['id']}" for q in _questions("reco_tools") if q["tool"] == "get_customer_profile"}
    assert {"reco_tools::gq_recotools_profile_purchase_totals", "reco_tools::gq_recotools_profile_channel_split_equals_silver",
            "reco_tools::gq_recotools_profile_customer_without_purchases"} <= failed, sorted(failed)
    assert failed <= profile_ids, f"only the profile questions may fail: {sorted(failed - profile_ids)}"
