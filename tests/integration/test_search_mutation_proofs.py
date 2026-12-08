"""Mutation proofs for the search goldens (evals/search/golden_questions.yml): they must be able to FAIL.

Each case loads a pytest plugin that breaks a search function IN MEMORY (no file is touched), runs only the `search::`
golden questions in a subprocess and checks which ids fail. Needs the warehouse (read-only) and the RAG indexes.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)
ROOT = SETTINGS.repo_root
if not (ROOT / "var" / "rag" / "products.parquet").is_file() and not os.environ.get("FDP_RAG_DIR"):
    pytest.skip("RAG index not built", allow_module_level=True)
RUNNER = ROOT / "tests" / "integration" / "test_golden_questions.py"


def failing_search_goldens(tmp_path: Path, plugin: str | None) -> set[str]:
    env = dict(os.environ)
    cmd = [sys.executable, "-m", "pytest", str(RUNNER), "-q", "-p", "no:cacheprovider", "-k", "search::",
           f"--junitxml={tmp_path / 'r.xml'}"]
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


def test_baseline_has_no_failures(tmp_path):
    assert failing_search_goldens(tmp_path, None) == set()


def test_mutation_search_articles_ignores_filters(tmp_path):
    failed = failing_search_goldens(tmp_path, "mutation_search_ignore_filter")
    assert {"search::gq_search_art_filter_index_group_sport", "search::gq_search_art_filter_two_filters",
            "search::gq_search_art_filter_value_list", "search::gq_search_art_q16_black_wide_leg_trousers_filtered"} <= failed, \
        f"mutation survived or too few failures: {sorted(failed)}"


def test_mutation_search_knowledge_ignores_kind(tmp_path):
    failed = failing_search_goldens(tmp_path, "mutation_search_ignore_kind")
    assert {"search::gq_search_kn_kind_filter_playbook", "search::gq_search_kn_kind_filter_metric",
            "search::gq_search_kn_kind_filter_term", "search::gq_search_kn_net_sales_rule_rank1"} <= failed, sorted(failed)


def test_mutation_similar_returns_the_input(tmp_path):
    failed = failing_search_goldens(tmp_path, "mutation_search_similar_self")
    assert {"search::gq_search_sim_swimwear", "search::gq_search_sim_shoes", "search::gq_search_sim_excludes_input_every_k"} <= failed, sorted(failed)


def test_mutation_similar_is_unrelated(tmp_path):
    failed = failing_search_goldens(tmp_path, "mutation_search_similar_random")
    assert {f"search::gq_search_sim_{s}" for s in ("swimwear", "shoes", "nightwear", "accessories", "socks_tights", "underwear")} <= failed, \
        f"the same-group-above-chance property did not catch random neighbours: {sorted(failed)}"
