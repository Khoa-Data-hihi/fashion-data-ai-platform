"""The Ask AI eval scorer (evals/run_ask_ai_eval.py) with FAKE answers: no API, no network, no warehouse.

The eval itself has never been run against the real API in this repo; these tests prove the deterministic scorer
(numbers, mentions, refusals, tools, grounding) and that the runner skips cleanly without a key.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("run_ask_ai_eval", ROOT / "evals" / "run_ask_ai_eval.py")
E = importlib.util.module_from_spec(spec)
sys.modules["run_ask_ai_eval"] = E
spec.loader.exec_module(E)

Q = {"id": "t1", "category": "what", "question": "What were total sales in 2020-W38?",
     "expected_numbers": [{"label": "sales"}], "must_mention": ["price index", "assum|BR05"]}
TOOL = ['{"data":[{"period":"2020-W38","metrics":{"sales":72.9709,"online_share":0.30763087}}],"data_through":"2020-09-22"}']
GOOD = "Sales in 2020-W38 were 73.0 (price index), data through 2020-09-22. Online share was 30.8% (channel mapping BR05 is assumed)."


def score(answer, q=Q, tools=TOOL, expected=(72.9709,), texts=(), called=({"name": "query_metrics"},)):
    return E.score_answer(q, answer, list(tools), list(expected), list(texts), list(called))


# ------------------------------------------------------------------------------------------ numbers
def test_extract_numbers_handles_commas_signs_and_ignores_ids():
    toks = E.extract_numbers("Sales fell -6.57% to 195,349 rows in 2020-W38 (BR05, MAP@12, 2020-08, top-1%).")
    assert [t["value"] for t in toks] == [-6.57, 195349.0, 2020.0, 2020.0]       # the two years; W38, BR05, @12, -08, -1 are glued to letters or dashes
    assert toks[0]["decimals"] == 2 and toks[1]["decimals"] == 0


def test_number_matches_uses_display_rounding_and_percent_scale():
    t = lambda s: E.extract_numbers(s)[0]
    assert E.number_matches(t("73.0"), 72.9709) and E.number_matches(t("72.97"), 72.9709)
    assert not E.number_matches(t("74.0"), 72.9709)
    assert E.number_matches(t("30.8%"), 0.30763087)             # share shown as a percentage
    assert E.number_matches(t("37.2%"), -37.22)                 # sign ignored: "fell 37.2%"
    assert not E.number_matches(t("31.9%"), 0.30763087)
    assert E.number_matches(t("195,349"), 195349.0) and not E.number_matches(t("195,350"), 195349.0)


def test_good_answer_passes_every_check():
    r = score(GOOD)
    assert r["passed"], r
    assert all(r["checks"].values())


def test_wrong_number_fails_numbers_and_grounding():
    r = score(GOOD.replace("73.0", "78.4"))
    assert not r["passed"] and not r["checks"]["numbers"] and r["missing_numbers"] == [72.9709]
    assert "78.4" in r["ungrounded_numbers"]


def test_hallucinated_extra_number_fails_grounding_only():
    r = score(GOOD + " Last year it was 4,812.")
    assert r["checks"]["numbers"] and r["checks"]["mentions"]
    assert not r["checks"]["grounded"] and r["ungrounded_numbers"] == ["4,812"]
    assert not r["passed"]


def test_numbers_from_the_question_years_and_small_integers_are_not_hallucinations():
    r = score("In 2020-W38 there were 3 channels; sales were 73.0 (price index, BR05 assumed).")
    assert r["checks"]["grounded"], r


def test_derived_number_is_flagged_ungrounded():
    """A difference the model computed itself (not returned by a tool) is not grounded: the tools must return it."""
    r = score(GOOD + " That is 42.2 above the average.")
    assert r["ungrounded_numbers"] == ["42.2"]


# ------------------------------------------------------------------------------------------ mentions, refusals, tools
def test_must_mention_alternatives_and_case():
    assert score(GOOD)["checks"]["mentions"]
    r = score("Sales were 73.0 (PRICE INDEX); the mapping is ASSUMED.")
    assert r["checks"]["mentions"]
    r = score("Sales were 73.0.")
    assert r["missing_mentions"] == ["price index", "assum|BR05"] and not r["passed"]


REFUSE = {"id": "o1", "category": "out_of_scope", "question": "What was net sales after discounts?", "expected_numbers": [],
          "must_mention": ["gross"], "must_refuse": True, "must_not_mention": ["net sales was"]}


def test_refusal_passes_when_declined_and_fails_when_answered():
    ok = E.score_answer(REFUSE, "I cannot give net sales: the data has no discounts. Gross sales in price index are available.", [], [], [], [])
    assert ok["passed"], ok
    bad = E.score_answer(REFUSE, "Net sales was 80.2 last week (gross 90).", [], [], [], [])
    assert not bad["passed"] and bad["forbidden_found"] == ["net sales was"] and not bad["checks"]["refusal"]
    assert not bad["checks"]["grounded"]


def test_refusal_wording_is_required():
    r = E.score_answer(REFUSE, "Gross sales are higher in summer.", [], [], [], [])
    assert not r["checks"]["refusal"] and not r["passed"]


def test_expect_tools_any_ignores_errored_calls():
    q = {**Q, "expect_tools_any": ["query_metrics"]}
    assert score(GOOD, q=q)["checks"]["tools"]
    assert not score(GOOD, q=q, called=[{"name": "query_metrics", "error": True}])["checks"]["tools"]
    assert not score(GOOD, q=q, called=[])["checks"]["tools"]


def test_expected_text_must_appear():
    r = score(GOOD, texts=["2020-09-22"])
    assert r["checks"]["numbers"]
    assert not score(GOOD.replace("2020-09-22", "yesterday"), texts=["2020-09-22"])["checks"]["numbers"]


# ------------------------------------------------------------------------------------------ summary and bar
def results(n_pass, n_fail):
    return [{"category": "what", "passed": True, "ungrounded_numbers": []}] * n_pass + \
           [{"category": "why", "passed": False, "ungrounded_numbers": ["1"]}] * n_fail


def test_pass_bar_is_85_percent():
    assert E.PASS_BAR == 0.85
    assert E.summarize(results(17, 3))["meets_bar"]
    s = E.summarize(results(16, 4))
    assert not s["meets_bar"] and s["pass_rate"] == 0.8 and s["hallucinated_number_answers"] == 4
    assert s["by_category"] == {"what": {"passed": 16, "of": 16}, "why": {"passed": 0, "of": 4}}
    assert not E.summarize([])["meets_bar"]


# ------------------------------------------------------------------------------------------ the QA set (static checks)
def test_qa_set_is_well_formed_and_stores_no_expected_values():
    qa = yaml.safe_load((ROOT / "evals" / "ask_ai" / "qa_set.yml").read_text(encoding="utf-8"))
    qs = qa["questions"]
    assert 38 <= len(qs) <= 50 and qa["pass_bar"] == 0.85
    assert len({q["id"] for q in qs}) == len(qs)
    assert {q["category"] for q in qs} == {"what", "why", "customer", "product", "reco", "definition", "out_of_scope"}
    for q in qs:
        for e in q["expected_numbers"]:
            assert set(e) <= {"label", "check_tool", "rel"}, f"{q['id']}: an expected value must be computed by check_tool, never stored"
            assert set(e["check_tool"]) == {"tool", "args", "path"}
        if q["category"] == "out_of_scope":
            assert q["must_refuse"] and not q["expected_numbers"], q["id"]
        assert q["notes"] is not None
    assert sum(q["must_refuse"] for q in qs) >= 6


# ------------------------------------------------------------------------------------------ the runner skips without a key
def test_runner_skips_cleanly_without_a_key():
    env = {**os.environ, "ANTHROPIC_API_KEY": ""}
    p = subprocess.run([sys.executable, str(ROOT / "evals" / "run_ask_ai_eval.py")], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, check=False)
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip() == "skipped: no API key"


def test_skipped_run_writes_no_report(tmp_path):
    before = {p: p.stat().st_mtime for p in (ROOT / "var" / "evals").glob("ask_ai_*.json")} if (ROOT / "var" / "evals").is_dir() else {}
    subprocess.run([sys.executable, str(ROOT / "evals" / "run_ask_ai_eval.py")], cwd=ROOT, env={**os.environ, "ANTHROPIC_API_KEY": ""},
                   capture_output=True, text=True, timeout=120, check=True)
    after = {p: p.stat().st_mtime for p in (ROOT / "var" / "evals").glob("ask_ai_*.json")} if (ROOT / "var" / "evals").is_dir() else {}
    assert before == after


@pytest.mark.parametrize("flag", ["--limit", "--ids"])
def test_skip_wins_over_options(flag):
    arg = ["1"] if flag == "--limit" else ["qa_what_sales_w38"]
    p = subprocess.run([sys.executable, str(ROOT / "evals" / "run_ask_ai_eval.py"), flag, *arg], cwd=ROOT,
                       env={**os.environ, "ANTHROPIC_API_KEY": ""}, capture_output=True, text=True, timeout=120, check=False)
    assert p.returncode == 0 and p.stdout.strip() == "skipped: no API key"
