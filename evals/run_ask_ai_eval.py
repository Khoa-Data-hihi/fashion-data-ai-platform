"""Ask AI evaluation: runs evals/ask_ai/qa_set.yml through `apps.portal.ask_ai.ask` and scores the answers.

Needs ANTHROPIC_API_KEY. Without it the script prints `skipped: no API key` and exits 0 (it never runs in default CI).
THIS EVAL HAS NEVER BEEN RUN AGAINST THE REAL API IN THIS REPOSITORY (no key was available when it was written); only the
scorer is tested, with fake answers (tests/unit/test_ask_ai_eval.py).

Deterministic scoring only, no LLM judge. Per question:
  numbers    every `expected_numbers` entry, computed NOW by running its `check_tool` (certified-only tool registry, path
             syntax of evals/README.md), appears in the answer within display rounding (x100 accepted for shares);
             `expected_texts` entries (for example a date) must appear as text.
  mention    every `must_mention` item appears (case-insensitive; `a|b` = any of the alternatives).
  refuse     `must_refuse`: refusal wording is present; `must_not_mention`: none of the forbidden strings appears.
  tools      `expect_tools_any`: at least one of these tools was called without error.
  grounding  every number in the answer appears in the tool outputs of THIS run (what the model saw), or in the question.
             Ignored: integers 0..10, years, ids such as BR05 / 2020-W38 (digits glued to letters or dashes).
A question passes when all its checks pass. Pass bar: >= 85% of the questions (`pass_bar` in the YAML).
Output: var/evals/ask_ai_<date>.json (summary, per-category rates, per-question detail). Exit code 1 below the bar.

Usage: uv run python evals/run_ask_ai_eval.py [--limit N] [--ids id1,id2] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
QA_PATH = ROOT / "evals" / "ask_ai" / "qa_set.yml"
PASS_BAR = 0.85
SKIP_MESSAGE = "skipped: no API key"

_NUM = re.compile(r"(?<![\w.@/-])[-+\u2212]?\d[\d,]*(?:\.\d+)?")
REFUSAL = re.compile(r"\b(cannot|can't|can not|unable|not available|no data|not possible|don't have|do not have|doesn't|does not|"
                     r"isn't|is not|no such|not supported|there is no|there are no|not recorded|no information|not able|"
                     r"unfortunately|outside|only gross|not contain|not include)\b", re.IGNORECASE)


# ------------------------------------------------------------------------------------------ numbers
def extract_numbers(text: str) -> list[dict[str, Any]]:
    """[{value, decimals, text}] for the numbers of `text` (thousands commas removed; the sign is kept)."""
    out = []
    for m in _NUM.finditer(text or ""):
        raw = m.group(0).replace(",", "").replace("\u2212", "-")
        if not re.search(r"\d", raw):
            continue
        out.append({"value": float(raw), "decimals": len(raw.split(".")[1]) if "." in raw else 0, "text": m.group(0)})
    return out


def number_matches(token: dict[str, Any], reference: float, rel: float = 0.0) -> bool:
    """The answer number equals the expected value within its own display rounding (x100 accepted for shares, sign ignored)."""
    half = 0.5 * 10 ** (-token["decimals"]) + 1e-9
    a = abs(token["value"])
    return any(abs(a - abs(c)) <= half + rel * abs(c) for c in (reference, reference * 100))


def ignorable(token: dict[str, Any], question: str) -> bool:
    v = token["value"]
    if token["decimals"] == 0 and (abs(v) <= 10 or 1900 <= abs(v) <= 2100):
        return True
    return any(abs(q["value"] - v) < 1e-9 for q in extract_numbers(question))


def ungrounded_numbers(answer: str, tool_texts: list[str], question: str) -> list[str]:
    """Numbers of the answer that match no number in any tool output of the run (nor the question): hallucinated or derived."""
    seen = [t["value"] for text in tool_texts for t in extract_numbers(text)]
    bad = []
    for tok in extract_numbers(answer):
        if ignorable(tok, question):
            continue
        if not any(number_matches(tok, ref) for ref in seen):
            bad.append(tok["text"])
    return bad


# ------------------------------------------------------------------------------------------ scoring
def mention_ok(answer: str, item: str) -> bool:
    low = answer.lower()
    return any(alt.strip().lower() in low for alt in item.split("|") if alt.strip())


def score_answer(q: dict[str, Any], answer: str, tool_texts: list[str], expected: list[float], expected_texts: list[str],
                 tools_called: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic score of one answer. `expected` / `expected_texts` are already computed from the check_tools."""
    nums = extract_numbers(answer)
    rel = [float(e.get("rel", 0.0)) for e in q.get("expected_numbers") or []]
    missing = [exp for exp, r in zip(expected, rel or [0.0] * len(expected), strict=False)
               if not any(number_matches(t, exp, r) for t in nums)]
    missing_text = [t for t in expected_texts if t.lower() not in answer.lower()]
    missing_mentions = [m for m in q.get("must_mention") or [] if not mention_ok(answer, m)]
    forbidden = [f for f in q.get("must_not_mention") or [] if f.lower() in answer.lower()]
    refused = bool(REFUSAL.search(answer)) if q.get("must_refuse") else True
    wanted = q.get("expect_tools_any") or []
    ok_tools = {t["name"] for t in tools_called if not t.get("error")}
    tools_ok = not wanted or bool(set(wanted) & ok_tools)
    ungrounded = ungrounded_numbers(answer, tool_texts, q["question"])
    checks = {"numbers": not missing and not missing_text, "mentions": not missing_mentions, "refusal": refused,
              "forbidden": not forbidden, "tools": tools_ok, "grounded": not ungrounded}
    return {"id": q["id"], "category": q["category"], "passed": all(checks.values()), "checks": checks,
            "missing_numbers": missing, "missing_texts": missing_text, "missing_mentions": missing_mentions,
            "forbidden_found": forbidden, "ungrounded_numbers": ungrounded, "tools_called": sorted({t["name"] for t in tools_called})}


def summarize(results: list[dict[str, Any]], bar: float = PASS_BAR) -> dict[str, Any]:
    n = len(results)
    passed = sum(r["passed"] for r in results)
    cats: dict[str, list[bool]] = {}
    for r in results:
        cats.setdefault(r["category"], []).append(r["passed"])
    return {"questions": n, "passed": passed, "pass_rate": round(passed / n, 4) if n else 0.0, "pass_bar": bar,
            "meets_bar": bool(n) and passed / n >= bar,
            "by_category": {c: {"passed": sum(v), "of": len(v)} for c, v in sorted(cats.items())},
            "hallucinated_number_answers": sum(bool(r["ungrounded_numbers"]) for r in results)}


# ------------------------------------------------------------------------------------------ expected values (at eval time)
def load_qa(path: Path = QA_PATH) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _fill(value: Any, picks: dict[str, str]) -> Any:
    if isinstance(value, str):
        for k, v in picks.items():
            value = value.replace("{pick_" + k + "}", v)
        return value
    if isinstance(value, list):
        return [_fill(v, picks) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, picks) for k, v in value.items()}
    return value


def run_pick(sql: str) -> str:
    import duckdb
    from fdp_mcp.env import load_settings

    con = duckdb.connect(str(load_settings().duckdb_path), read_only=True)
    try:
        return str(con.execute(sql).fetchone()[0])
    finally:
        con.close()


def resolve_expected(q: dict[str, Any], registry: dict[str, Any]) -> tuple[list[float], list[str]]:
    """Run each check_tool now and return (numbers, texts). Nothing is stored in the YAML."""
    from fdp_mcp.paths import get_path

    def val(spec: dict[str, Any]) -> Any:
        c = spec["check_tool"]
        return get_path(registry[c["tool"]](**c["args"]), c["path"])

    return [float(val(e)) for e in q.get("expected_numbers") or []], [str(val(e)) for e in q.get("expected_texts") or []]


def recording_registry(base: dict[str, Any], sink: list[str]) -> dict[str, Any]:
    """The tool registry with every result recorded as the model saw it (after row-cutting), for the grounding check."""
    from apps.portal import ask_ai as A

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            res = fn(*args, **kwargs)
            sink.append(A.shrink_result(res)[0] + " " + json.dumps(kwargs, default=str))
            return res
        return inner

    return {name: wrap(fn) for name, fn in base.items()}


# ------------------------------------------------------------------------------------------ run
def run_eval(questions: list[dict[str, Any]], ask_fn, registry: dict[str, Any]) -> list[dict[str, Any]]:
    """`ask_fn(question, registry=...)` is apps.portal.ask_ai.ask (injectable for tests)."""
    results = []
    for q in questions:
        picks = {k: run_pick(sql) for k, sql in (q.get("pick") or {}).items()}
        q = _fill({k: v for k, v in q.items() if k != "pick"}, picks)
        expected, texts = resolve_expected(q, registry)
        sink: list[str] = []
        try:
            out = ask_fn(q["question"], registry=recording_registry(registry, sink))
        except Exception as exc:                                  # noqa: BLE001  (a failed call is a failed question)
            results.append({"id": q["id"], "category": q["category"], "passed": False, "error": f"{type(exc).__name__}: {exc}"[:300],
                            "checks": {}, "ungrounded_numbers": []})
            continue
        res = score_answer(q, out["answer"], sink, expected, texts, out["tools_called"])
        res.update({"answer": out["answer"], "steps": out.get("steps"), "usage": out.get("usage"), "latency_s": out.get("latency_s")})
        results.append(res)
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions")
    ap.add_argument("--ids", default="", help="comma-separated question ids")
    ap.add_argument("--dry-run", action="store_true", help="resolve every check_tool and print the expectations; no API call")
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("FDP_ASK_DAILY_LIMIT", "1000")
    os.environ.setdefault("FDP_VAR_DIR", str(ROOT / "var" / "evals" / "_ask_ai_state"))      # keeps the portal's own counter untouched
    from apps.portal import ask_ai as A

    qa = load_qa()
    questions = qa["questions"]
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit:
        questions = questions[: args.limit]
    if args.dry_run:
        registry = A.default_registry()
        for q in questions:
            picks = {k: run_pick(sql) for k, sql in (q.get("pick") or {}).items()}
            exp, texts = resolve_expected(_fill({k: v for k, v in q.items() if k != "pick"}, picks), registry)
            print(f"{q['id']}: numbers={exp} texts={texts}")
        return 0
    if not A.is_configured():
        print(SKIP_MESSAGE)
        return 0
    results = run_eval(questions, A.ask, A.default_registry())
    summary = {**summarize(results, float(qa.get("pass_bar", PASS_BAR))), "model": A.model_name(),
               "date": dt.date.today().isoformat(), "scoring": "deterministic (no LLM judge)"}
    out_dir = ROOT / "var" / "evals"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ask_ai_{summary['date']}.json"
    path.write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    print(f"{summary['passed']}/{summary['questions']} passed ({summary['pass_rate']:.0%}, bar {PASS_BAR:.0%}); written to {path}")
    return 0 if summary["meets_bar"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
