"""Golden runs of the six analysis-* skills (evals/skills/<skill>/golden_run.yml) on the sample warehouse.

For each skill:
  (a) `fdp_mcp.reports.precheck` of the committed report passes (every evidence entry re-executed, no bare number);
  (b) each key number of the YAML (copied from the skill's `## Golden run` table, never from the report) equals a FRESH tool
      call (path resolved with `fdp_mcp.paths.get_path`) within `abs_tolerance`, and the report's own evidence entry
      agrees with it;
  (c) the required sections, `data_through` and the 'synthetic' caveat (plus BR05 where the YAML says so) are present.
Mutation proofs run on TEMP copies of a report: a changed evidence value, an uncited number and `status: reviewed` without
a reviewer must each make the precheck fail. The committed reports are never touched.
Label: EXACT on the SYNTHETIC sample (tooling validation, not H&M facts).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest
import yaml
from fdp_mcp import reports as R
from fdp_mcp.env import load_settings
from fdp_mcp.paths import get_path

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

ROOT = SETTINGS.repo_root
RUNS = sorted((ROOT / "evals" / "skills").glob("*/golden_run.yml"))
SKILLS = sorted(p.name for p in (ROOT / ".claude" / "skills").glob("analysis-*") if p.is_dir())
TOOLS = R.default_tools()
MUT = "analysis-weekly-business-review"        # the report used for the mutation proofs


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


RUN_BY_SKILL = {load(p)["skill"]: load(p) for p in RUNS}
_cache: dict[str, object] = {}


def fresh(tool: str, args: dict):
    key = json.dumps([tool, args], sort_keys=True)
    if key not in _cache:
        _cache[key] = TOOLS[tool](**args)
    return _cache[key]


def test_every_analysis_skill_has_a_golden_run():
    assert len(SKILLS) == 6, SKILLS
    assert sorted(RUN_BY_SKILL) == SKILLS, f"skills without evals/skills/<skill>/golden_run.yml: {sorted(set(SKILLS) - set(RUN_BY_SKILL))}"
    for skill, run in RUN_BY_SKILL.items():
        assert run["key_numbers"] and len(run["key_numbers"]) >= 5, f"{skill}: at least 5 key numbers"
        assert "synthetic" in run["required_text"], skill


@pytest.fixture(params=sorted(RUN_BY_SKILL), ids=sorted(RUN_BY_SKILL))
def run(request):
    return RUN_BY_SKILL[request.param]


def test_golden_run_table_in_skill_matches_the_yaml(run):
    """A skill either links to its golden_run.yml (the single source of numbers) or repeats them in a table that must
    match the YAML: same report, same paths, same expected numbers."""
    text = (ROOT / ".claude" / "skills" / run["skill"] / "SKILL.md").read_text(encoding="utf-8").split("## Golden run")[1]
    assert f"`{run['report']}`" in text
    if f"evals/skills/{run['skill']}/golden_run.yml" in text:
        assert "| Expected |" not in text, f"{run['skill']}: link to the YAML or keep a table, not both"
        return
    for n in run["key_numbers"]:
        assert f"`{n['path']}`" in text and re.search(rf"\|\s*{re.escape(str(n['expected']))}\s*\|", text), \
            f"{run['skill']} {n['id']}: path or expected value not in the skill's Golden run table"


def test_precheck_of_the_committed_report_passes(run):
    res = R.precheck(ROOT / run["report"], rerun=True)
    assert res.ok and res.reran and res.evidence_checked >= 5, res.format()
    assert res.errors == []


def golden_problems(run: dict, report: Path) -> list:
    """Key numbers that differ from a fresh tool call, or whose evidence entry in `report` differs from the golden number."""
    rep = R.parse_report(report)
    by_id = {e["id"]: e for e in rep.evidence}
    bad = []
    for n in run["key_numbers"]:
        got = get_path(fresh(n["tool"], n["args"]), n["path"])
        exp, tol = n["expected"], n["abs_tolerance"] + 1e-12
        if not isinstance(got, (int, float)) or not math.isclose(got, exp, rel_tol=0, abs_tol=tol):
            bad.append((n["id"], n["label"], got, exp))
        ev = by_id[n["evidence_id"]]
        assert (ev["tool"], ev["path"]) == (n["tool"], n["path"]), f"{n['id']}: evidence {n['evidence_id']} is another call"
        if not math.isclose(ev["value"], exp, rel_tol=0, abs_tol=tol):
            bad.append((n["id"], "report evidence differs from the golden number", ev["value"], exp))
    return bad


def test_key_numbers_equal_fresh_tool_output(run):
    bad = golden_problems(run, ROOT / run["report"])
    assert not bad, f"{run['skill']}: (id, label, got, expected) {bad}"


def test_mutation_golden_comparison_catches_a_drifted_evidence_value(tmp_path):
    """A report whose evidence value drifted by +1.0 (inside the pre-check's tolerance, see the defect test below) is caught here."""
    run = RUN_BY_SKILL[MUT]
    src = (ROOT / run["report"]).read_text(encoding="utf-8")
    dst = tmp_path / "drifted.md"
    dst.write_text(src.replace("    value: 72.9709" + chr(10), "    value: 73.9709" + chr(10), 1), encoding="utf-8")
    bad = golden_problems(run, dst)
    assert bad and bad[0][0] == "N1", bad


def test_tool_results_carry_the_golden_data_through(run):
    for n in run["key_numbers"]:
        through = fresh(n["tool"], n["args"]).get("data_through")
        if through is not None:
            assert str(through)[:10] == run["data_through"], f"{n['id']}: {through} != {run['data_through']}"


def test_report_sections_data_through_and_caveat(run):
    rep = R.parse_report(ROOT / run["report"])
    assert str(rep.meta["data_through"])[:10] == run["data_through"]
    assert rep.meta["skill"] == run["skill"]
    heads = re.findall(r"^## (.+)$", rep.body, re.MULTILINE)
    assert heads == run["required_sections"], f"sections {heads}"
    low = rep.body.lower()
    for word in run["required_text"]:
        assert word.lower() in low, f"{run['skill']}: report lacks {word!r}"
    assert "synthetic sample: validates tooling, not h&m facts" in low
    assert rep.meta["status"] == "draft" and rep.meta["reviewer"] is None, "a golden report stays a draft until a human reviews it"


# ------------------------------------------------------------------------------------------ mutation proofs (temp copies)

@pytest.fixture
def tmp_report(tmp_path):
    src = ROOT / RUN_BY_SKILL[MUT]["report"]
    dst = tmp_path / src.name
    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return dst


def test_mutation_baseline_copy_passes(tmp_report):
    res = R.precheck(tmp_report, rerun=True)
    assert res.ok, res.format()


def test_mutation_changed_evidence_value_fails(tmp_report):
    text = tmp_report.read_text(encoding="utf-8")
    new, n = re.subn(r"(?m)^(    value: )(72\.9709)$", r"\g<1>150.0", text, count=1)         # evidence E2: sales W38
    assert n == 1
    tmp_report.write_text(new, encoding="utf-8")
    res = R.precheck(tmp_report, rerun=True)
    assert not res.ok and any("value changed" in e for e in res.errors), res.format()


def test_evidence_tolerance_is_absolute_only(tmp_report):
    """Regression of the fixed defect: tolerance was used as rel_tol AND abs_tol, so 0.05 let a value drift by 5%."""
    text = tmp_report.read_text(encoding="utf-8")
    new, n = re.subn(r"(?m)^(    value: )(72\.9709)$", r"\g<1>73.9709", text, count=1)     # +1.0 on E2 (tolerance 0.05)
    assert n == 1
    tmp_report.write_text(new, encoding="utf-8")
    res = R.precheck(tmp_report, rerun=True)
    assert any("value changed" in e for e in res.errors), "a +1.0 drift of an evidence value with tolerance 0.05 was not detected"


def test_mutation_uncited_number_fails(tmp_report):
    text = tmp_report.read_text(encoding="utf-8")
    new = text.replace("## Next questions", "- Sales also grew by 4321 last quarter.\n\n## Next questions", 1)
    assert new != text
    tmp_report.write_text(new, encoding="utf-8")
    res = R.precheck(tmp_report, rerun=True)
    assert not res.ok and any("untraced number" in e for e in res.errors), res.format()


@pytest.mark.parametrize("reviewer", ["null", "claude", '"analyst agent"'])
def test_mutation_reviewed_without_a_human_reviewer_fails(tmp_report, reviewer):
    text = tmp_report.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^status: draft$", "status: reviewed", text, count=1)
    new = re.sub(r"(?m)^reviewer: null$", f"reviewer: {reviewer}", new, count=1)
    assert new != text
    tmp_report.write_text(new, encoding="utf-8")
    res = R.precheck(tmp_report, rerun=False)
    assert not res.ok and any("without a valid reviewer" in e for e in res.errors), res.format()


def test_mutation_missing_synthetic_caveat_fails(tmp_report):
    text = tmp_report.read_text(encoding="utf-8")
    tmp_report.write_text(re.sub(r"(?i)synthetic", "artificial", text), encoding="utf-8")
    res = R.precheck(tmp_report, rerun=False)
    assert not res.ok and any("synthetic" in e for e in res.errors), res.format()


def test_mutation_a_golden_number_that_drifts_is_caught(run):
    """The golden comparison itself can fail: an expected value that is 1% off is rejected."""
    n = run["key_numbers"][0]
    got = get_path(fresh(n["tool"], n["args"]), n["path"])
    assert not math.isclose(got, n["expected"] * 1.01 + (1 if n["expected"] == 0 else 0), rel_tol=0, abs_tol=n["abs_tolerance"] + 1e-12)
