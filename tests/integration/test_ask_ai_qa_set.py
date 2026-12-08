"""The Ask AI QA set against the sample warehouse WITHOUT the API: every check_tool resolves to a number (or text), and the
eval pipeline (expected values -> recorded tool outputs -> scorer) works with FAKE askers.

NEVER run against the real API in this repo: a perfect fake asker scores 100%, a hallucinating one is caught by grounding.
"""
from __future__ import annotations

import importlib.util
import math
import sys

import pytest
from fdp_mcp.env import load_settings
from fdp_mcp.paths import get_path

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)
ROOT = SETTINGS.repo_root
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("run_ask_ai_eval", ROOT / "evals" / "run_ask_ai_eval.py")
E = importlib.util.module_from_spec(spec)
sys.modules["run_ask_ai_eval"] = E
spec.loader.exec_module(E)

from apps.portal import ask_ai as A

QS = E.load_qa()["questions"]
REGISTRY = A.default_registry()


def test_every_check_tool_resolves_on_the_sample():
    for q in QS:
        picks = {k: E.run_pick(sql) for k, sql in (q.get("pick") or {}).items()}
        q = E._fill({k: v for k, v in q.items() if k != "pick"}, picks)
        nums, texts = E.resolve_expected(q, REGISTRY)
        assert len(nums) == len(q["expected_numbers"]) and all(math.isfinite(n) for n in nums), q["id"]
        assert len(texts) == len(q.get("expected_texts") or []) and all(texts), q["id"]


def test_expected_values_match_the_skill_golden_numbers():
    """Cross-check with an independent source: the golden-run YAMLs carry the same numbers for the shared questions."""
    by_id = {q["id"]: q for q in QS}
    nums, _ = E.resolve_expected(by_id["qa_why_sales_w10_w14"], REGISTRY)
    assert nums == [-37.22]
    nums, _ = E.resolve_expected(by_id["qa_reco_blend_map"], REGISTRY)
    assert nums == [0.0247]


def fake_asker(by_text, hallucinate=False, refuse_everything=False):
    """A scripted 'model': calls the check tools through the recording registry and writes an answer that quotes them."""
    def ask(question, *, registry):
        q = by_text[question]
        called = []
        parts = []
        for e in q.get("expected_numbers") or []:
            c = e["check_tool"]
            value = get_path(registry[c["tool"]](**c["args"]), c["path"])
            called.append({"name": c["tool"], "args": c["args"], "error": False})
            parts.append(f"{e['label']}: {value:.4f}" if abs(value) < 1 else f"{e['label']}: {value}")
        for t in q.get("expected_texts") or []:
            c = t["check_tool"]
            parts.append(f"{t['label']}: {get_path(registry[c['tool']](**c['args']), c['path'])}")
            called.append({"name": c["tool"], "args": c["args"], "error": False})
        for tool in q.get("expect_tools_any") or []:
            if not any(c["name"] == tool for c in called):
                called.append({"name": tool, "args": {}, "error": False})
        words = " ".join(m.split("|")[0] for m in q.get("must_mention") or [])
        text = "; ".join(parts) + f". {words}"
        if q["must_refuse"] or refuse_everything:
            text = "I cannot answer that from the data. " + text
        if hallucinate:
            text += " Compared with 98,765 last year."
        return {"answer": text, "tools_called": called, "steps": 1, "usage": {}, "latency_s": 0.0}
    return ask


def test_pipeline_with_a_perfect_fake_asker_passes_everything():
    questions = [q for q in QS if q["id"] not in ("qa_cust_profile_lines", "qa_reco_for_customer")]
    by_text = {q["question"]: q for q in questions}
    results = E.run_eval(questions, fake_asker(by_text), REGISTRY)
    failed = [(r["id"], r.get("checks"), r.get("missing_numbers"), r.get("missing_mentions"), r.get("ungrounded_numbers"), r.get("error"))
              for r in results if not r["passed"]]
    assert not failed, failed
    assert E.summarize(results)["meets_bar"]


def test_pipeline_catches_a_hallucinating_asker():
    questions = [q for q in QS if q["id"] in ("qa_what_sales_w38", "qa_cust_new_aug", "qa_oos_region")]
    by_text = {q["question"]: q for q in questions}
    results = E.run_eval(questions, fake_asker(by_text, hallucinate=True), REGISTRY)
    assert all(not r["passed"] and r["ungrounded_numbers"] == ["98,765"] for r in results), results
    assert not E.summarize(results)["meets_bar"]


def test_pipeline_catches_an_asker_that_never_refuses():
    q = next(x for x in QS if x["id"] == "qa_oos_region")
    results = E.run_eval([q], lambda question, registry: {"answer": "Ladieswear sells the most.", "tools_called": [], "steps": 1}, REGISTRY)
    assert not results[0]["passed"] and not results[0]["checks"]["refusal"]


def test_a_failing_api_call_is_a_failed_question_not_a_crash():
    q = QS[0]

    def boom(question, registry):
        raise RuntimeError("API down")

    results = E.run_eval([q], boom, REGISTRY)
    assert results[0]["passed"] is False and "API down" in results[0]["error"]
