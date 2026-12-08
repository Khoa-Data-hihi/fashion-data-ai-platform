"""Every question of docs/problem-statement.md flagged `answerable: yes` must be referenced by a golden question.

A golden question references a problem-statement id (Q01 ...) through a `covers: [Q01, ...]` field, or by naming the id
in its `question` or `notes`. Needs no warehouse. Uncovered ids are listed in the failure message.

Questions that CANNOT be covered yet are listed in NOT_COVERABLE with the reason; each one has its own strict xfail test:
when a golden question starts to cover it, the xfail turns into a failure, which is the reminder to delete the entry.
Do not add an id here to make the test pass: add the golden question (or fix the tool) instead.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ROW = re.compile(r"^\|\s*(Q\d{2})\s*\|(.*)\|\s*$")

# id -> reason. These are `answerable: yes` in the problem statement but no MCP tool or golden question can test them yet.
# Empty since phase 6: Q16 (`search_articles`) and Q22 (`search_knowledge`) are covered by evals/search/golden_questions.yml.
NOT_COVERABLE: dict[str, str] = {}


def problem_statement_questions() -> dict[str, str]:
    """id -> answerable flag text (the last column of every question table)."""
    out = {}
    for line in (ROOT / "docs" / "problem-statement.md").read_text(encoding="utf-8").splitlines():
        m = ROW.match(line)
        if m:
            out[m.group(1)] = m.group(2).rsplit("|", 1)[-1].strip().lower()
    return out


def covered_ids() -> dict[str, list[str]]:
    covered: dict[str, list[str]] = {}
    for f in sorted((ROOT / "evals").glob("*/golden_questions.yml")):
        for q in yaml.safe_load(f.read_text(encoding="utf-8"))["questions"]:
            refs = set(q.get("covers") or []) | set(re.findall(r"\bQ\d{2}\b", f"{q.get('question', '')} {q.get('notes', '')}"))
            for r in refs:
                covered.setdefault(r, []).append(f"{f.parent.name}::{q['id']}")
    return covered


YES = sorted(i for i, flag in problem_statement_questions().items() if flag.startswith("yes"))


def test_problem_statement_table_is_parsed():
    qs = problem_statement_questions()
    assert len(qs) >= 27 and YES, "question bank not found in docs/problem-statement.md"
    assert {"Q01", "Q13", "Q23"} <= set(qs)


def test_every_answerable_yes_question_has_a_golden_question():
    covered = covered_ids()
    missing = [q for q in YES if q not in covered and q not in NOT_COVERABLE]
    assert not missing, f"answerable-yes questions without a golden question (add `covers: [..]`): {missing}"


def test_covers_ids_exist_in_the_problem_statement():
    known = set(problem_statement_questions())
    unknown = sorted(set(covered_ids()) - known)
    assert not unknown, f"golden questions reference unknown problem-statement ids: {unknown}"


def test_allowlist_only_holds_answerable_yes_questions():
    stale = [q for q in NOT_COVERABLE if q not in YES]
    assert not stale, f"allowlisted ids that are not `answerable: yes`: {stale}"


@pytest.mark.parametrize("qid", sorted(NOT_COVERABLE) or [None])
@pytest.mark.xfail(strict=True, reason="no tool to test yet; see NOT_COVERABLE")
def test_not_coverable_question_is_still_uncovered(qid):
    if qid is None:
        pytest.xfail("nothing is allow-listed any more (strict xfail would otherwise report an unexpected pass)")
    assert qid in covered_ids(), f"{qid}: {NOT_COVERABLE[qid]}"


def test_q16_and_q22_are_covered_by_search_goldens():
    covered = covered_ids()
    assert any(c.startswith("search::") for c in covered.get("Q16", [])), covered.get("Q16")
    assert any(c.startswith("search::") for c in covered.get("Q22", [])), covered.get("Q22")
