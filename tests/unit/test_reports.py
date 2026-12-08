"""Review desk backend: pre-checks, exempt tokens, status transitions, CLI exit codes (fake tool registry, no warehouse)."""
import re
import textwrap

import pytest
import yaml
from fdp_mcp import reports as R
from fdp_mcp.paths import PathError, get_path

RESULT = {"data_through": "2020-09-22", "total_change": {"pct": -0.372, "abs": -1234.0},
          "rows": [{"k": "Online", "v": 1.5}, {"k": "Store", "v": 2.5}]}
CALLS = []


def fake_rca(**args):
    CALLS.append(args)
    return RESULT


TOOLS = {"analyze_rca": fake_rca}

BODY = """\
# Why did sales change? 2020-W10 vs 2020-W11

All figures come from synthetic sample data, as of 2020-09-22 (BR01, Q12).

1. Sales fell 37.2% [E1] between 2020-W10 and 2020-03 weeks.
2. The absolute change was -1,234 [E2], a big drop.

| Metric | Change |
|---|---|
| Sales | -37.2% [E1] |

Use `analyze_rca` or:

```
sample call
```
"""


def meta(**over):
    m = {"title": "T", "question": "Why?", "skill": "analysis-why-sales-changed", "created": "2020-09-23",
         "data_through": "2020-09-22", "generated_by": "claude-sonnet-5-5", "status": "draft", "reviewer": None,
         "evidence": [
             {"id": "E1", "tool": "analyze_rca", "args": {"metric": "sales", "p1": "2020-W10", "p2": "2020-W11"},
              "path": "total_change.pct", "value": -0.372, "display": "37.2%", "scale": 100},
             {"id": "E2", "tool": "analyze_rca", "args": {"metric": "sales", "p1": "2020-W10", "p2": "2020-W11"},
              "path": "total_change.abs", "value": -1234.0},
         ]}
    m.update(over)
    return m


def write(tmp_path, body=BODY, name="r.md", **over):
    p = tmp_path / name
    p.write_text("---\n" + yaml.safe_dump(meta(**over), sort_keys=False) + "---\n" + body, encoding="utf-8")
    return p


def check(p, **kw):
    kw.setdefault("tools", TOOLS)
    kw.setdefault("target", "sample")
    return R.precheck(p, **kw)


def errs(res, needle):
    return [e for e in res.errors if needle in e]


def test_good_report_passes_and_reruns_tools(tmp_path):
    CALLS.clear()
    res = check(write(tmp_path))
    assert res.ok, res.format()
    assert res.reran and res.evidence_checked == 2 and len(CALLS) == 1          # same args: one call (cached)
    assert "PASS" in res.summary()


def test_untraced_number_reports_line_and_token(tmp_path):
    body = BODY + "\nOnline grew 14.5 points.\n"
    res = check(write(tmp_path, body))
    (e,) = errs(res, "untraced number")
    assert "'14.5'" in e and "line " in e and e.split(":")[0].startswith("line")


def test_unknown_and_unused_evidence(tmp_path):
    res = check(write(tmp_path, BODY.replace("[E2]", "[E9]")))
    assert errs(res, "[E9] has no evidence entry") and errs(res, "evidence E2: defined but never cited")


def test_changed_value_detected(tmp_path, monkeypatch):
    changed = {**RESULT, "total_change": {"pct": -0.30, "abs": -1234.0}}
    res = check(write(tmp_path), tools={"analyze_rca": lambda **a: changed})
    assert errs(res, "evidence E1: value changed")


def test_tolerance_and_data_through(tmp_path):
    near = {**RESULT, "total_change": {"pct": -0.372 + 1e-9, "abs": -1234.0}}
    assert check(write(tmp_path), tools={"analyze_rca": lambda **a: near}).ok
    stale = {**RESULT, "data_through": "2020-09-15"}
    assert errs(check(write(tmp_path), tools={"analyze_rca": lambda **a: stale}), "data_through")


def test_path_and_tool_failures(tmp_path):
    ev = meta()["evidence"]
    ev[0]["path"] = "nope.x"
    assert errs(check(write(tmp_path, evidence=ev)), "does not resolve")
    ev = meta()["evidence"]
    ev[1]["tool"] = "ghost"
    assert errs(check(write(tmp_path, evidence=ev)), "unknown tool 'ghost'")

    def boom(**a):
        raise ValueError("bad period")
    assert errs(check(write(tmp_path), tools={"analyze_rca": boom}), "bad period")


def test_displayed_number_must_match_value_times_scale(tmp_path):
    res = check(write(tmp_path, BODY.replace("fell 37.2% [E1]", "fell 38.2% [E1]")))
    assert errs(res, "does not match evidence")
    ev = meta()["evidence"]
    ev[0]["display"] = "37.3%"
    res = check(write(tmp_path, evidence=ev))
    assert errs(res, "display '37.3%'")
    ev = meta()["evidence"]
    ev[0]["display"] = "37.20%"                                              # shown nowhere in the body
    assert errs(check(write(tmp_path, evidence=ev)), "not found in a sentence that cites [E1]")


def test_status_without_reviewer_and_front_matter(tmp_path):
    assert errs(check(write(tmp_path, status="reviewed")), "without a valid reviewer")
    assert errs(check(write(tmp_path, status="published", reviewer="claude")), "looks like an agent")
    assert not errs(check(write(tmp_path, status="reviewed", reviewer="Dana Lee")), "reviewer")
    assert errs(check(write(tmp_path, status="done")), "status 'done'")
    p = write(tmp_path)
    p.write_text(p.read_text().replace("skill: analysis-why-sales-changed\n", ""), encoding="utf-8")
    assert errs(check(p), "missing or empty key 'skill'")
    (tmp_path / "x.md").write_text("no front matter", encoding="utf-8")
    assert "no YAML front matter" in check(tmp_path / "x.md").errors[0]


def test_synthetic_caveat_only_for_sample(tmp_path):
    body = BODY.replace("synthetic ", "")
    assert errs(check(write(tmp_path, body)), "synthetic")
    assert not errs(check(write(tmp_path, body), target="full"), "synthetic")


def test_br05_caveat_required_for_channel_evidence(tmp_path):
    ev = meta()["evidence"]
    ev[1]["args"] = {"metric": "online_sales", "breakdown": "sales_channel"}
    assert errs(check(write(tmp_path, evidence=ev)), "BR05")
    body = BODY + "\nChannel split uses the mapping BR05, which is assumed, not confirmed.\n"
    assert not errs(check(write(tmp_path, body, evidence=ev)), "BR05")


@pytest.mark.parametrize("text", [
    "Weeks 2020-W10, 2020-W11 and months 2020-03; dates 2020-09-22; ids BR05, Q12, E1, W10, A5.",
    "In 2020 the plan had MAP@12 and p1/p2.",
    "Use `analyze_rca` here and ``also top5_items``.",
    "- list item without numbers\n  - nested item",
    "1) first\n2) second item text",
    "## Heading without numbers\n### Another one",
    "```\nno digits here\n```",
    "<!-- a comment without digits -->",
    "MAP at 12 on the top 5 lists.",
    "- Branch 2 of the tree: the top 1% share, ages 25-34 and 55+, mapping (1 = Store, 2 = Online).",
])
def test_exempt_tokens(tmp_path, text):
    res = check(write(tmp_path, BODY + "\n" + text + "\n"))
    assert res.ok, res.format()


def test_non_exempt_numbers_flagged(tmp_path):
    for text in ("Sales were 100.", "It rose 3.5%.", "- 4 items sold", "| a | 5 |"):
        assert errs(check(write(tmp_path, BODY + "\n" + text + "\n")), "untraced number"), text


def test_reference_at_end_of_sentence_and_after_period(tmp_path):
    body = BODY + "\nSales fell 37.2% and units 1,234 overall. [E1] [E2]\n"
    assert check(write(tmp_path, body)).ok
    body = BODY + "\nSales fell by 37.2% and units by 1,234 [E1, E2].\n"
    assert check(write(tmp_path, body)).ok


def test_set_status_flow_and_refusals(tmp_path):
    p = write(tmp_path)
    with pytest.raises(R.ReportError, match="not allowed"):
        R.set_status(p, "published", "Dana Lee", tools=TOOLS, target="sample")
    for bad in ("", "  ", "Claude", "AI", "my-agent", "Claude Code", "bot"):
        with pytest.raises(R.ReportError):
            R.set_status(p, "reviewed", bad)
    q = write(tmp_path, name="q.md", generated_by="Pat Writer")
    with pytest.raises(R.ReportError, match="author"):
        R.set_status(q, "reviewed", "pat writer")
    R.set_status(p, "reviewed", "Dana Lee")
    m = R.parse_report(p).meta
    assert m["status"] == "reviewed" and m["reviewer"] == "Dana Lee" and str(m["reviewed_at"]).startswith("20")
    assert m["evidence"] == meta()["evidence"]                                # nothing else changed
    with pytest.raises(R.ReportError, match="not allowed"):
        R.set_status(p, "draft", "Dana Lee")
    res = R.set_status(p, "published", "Dana Lee", tools=TOOLS, target="sample")
    assert res.ok and R.parse_report(p).meta["status"] == "published" and "published_at" in R.parse_report(p).meta
    with pytest.raises(R.ReportError, match="not allowed"):
        R.set_status(p, "reviewed", "Dana Lee")


def test_publish_requires_passing_precheck(tmp_path):
    p = write(tmp_path, BODY + "\nOnline grew 14.5 points.\n", status="reviewed", reviewer="Dana Lee")
    with pytest.raises(R.ReportError, match="passing pre-check"):
        R.set_status(p, "published", "Dana Lee", tools=TOOLS, target="sample")
    assert R.parse_report(p).meta["status"] == "reviewed"


def test_set_status_keeps_comments_and_format(tmp_path):
    p = tmp_path / "c.md"
    p.write_text(textwrap.dedent("""\
        ---
        title: T
        status: draft   # agent wrote it
        reviewer: null
        evidence: []
        ---
        Body 2020-W10.
        """), encoding="utf-8")
    R.set_status(p, "reviewed", "Dana Lee")
    text = p.read_text(encoding="utf-8")
    assert "reviewer: \"Dana Lee\"" in text and "reviewed_at:" in text and text.rstrip().endswith("Body 2020-W10.")


def test_list_reports(tmp_path):
    write(tmp_path, name="a.md")
    write(tmp_path, BODY + "\nBad 99.\n", name="b.md")
    (tmp_path / "README.md").write_text("# readme", encoding="utf-8")
    rows = R.list_reports(tmp_path, rerun=True, tools=TOOLS, target="sample")
    assert [r["file"] for r in rows] == ["a.md", "b.md"]
    assert rows[0]["precheck"]["ok"] and not rows[1]["precheck"]["ok"]
    assert rows[0]["title"] == "T" and rows[0]["status"] == "draft" and rows[0]["skill"].startswith("analysis")


def test_cli_exit_codes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FDP_REPORTS_DIR", str(tmp_path))
    monkeypatch.setattr(R, "default_tools", lambda: TOOLS)
    monkeypatch.setattr(R, "default_target", lambda: "sample")
    assert R.main(["check", "--all"]) == 0                                      # empty folder is tolerated
    good = write(tmp_path, name="good.md")
    assert R.main(["check", str(good)]) == 0
    bad = write(tmp_path, BODY + "\nOops 77.\n", name="bad.md")
    assert R.main(["check", str(bad)]) == 1
    assert R.main(["check", "--all"]) == 1
    assert "untraced number" in capsys.readouterr().out
    assert R.main(["list"]) == 0
    assert R.main(["review", str(good), "--reviewer", "Claude"]) == 1
    assert R.main(["review", str(good), "--reviewer", " "]) == 1
    assert R.main(["review", str(bad), "--reviewer", "Dana Lee", "--publish"]) == 1      # precheck fails
    assert R.parse_report(bad).meta["status"] == "reviewed"                     # reviewed step done, publish refused
    assert R.main(["review", str(good), "--reviewer", "Dana Lee", "--publish"]) == 0
    assert R.parse_report(good).meta["status"] == "published"


def test_shared_path_resolver():
    assert get_path(RESULT, "total_change.pct") == -0.372
    assert get_path(RESULT, "rows[k=Store].v") == 2.5 and get_path(RESULT, "rows[0].k") == "Online"
    assert get_path(RESULT, "rows[*].v") == [1.5, 2.5]
    with pytest.raises(PathError):
        get_path(RESULT, "rows[k=Nope].v")
    with pytest.raises(PathError):
        get_path(RESULT, "missing")


# ====================================================================================== Phase 6 review fixes (strict checker)
def body_with(extra):
    return BODY + "\n" + extra + "\n"


def evid(**over):
    """Evidence list of meta() with E1 patched."""
    ev = meta()["evidence"]
    ev[0].update(over)
    return ev


# ---- A1: every number is compared with a value cited in ITS sentence / row
@pytest.mark.parametrize("text", [
    "Sales were 99.9 and 12.5, baseline 37.2%. [E1]",
    "Sales were 99.9 units [E1] in total.",
    "| Sales | 99.9 | -37.2% [E1] |",
    "- Sales fell 37.2% [E1] and 55.5 units [E1].",
    "Sales fell 37.2% [E1] and 1,234 [E1, E2] and 7.7.",
])
def test_a1_every_number_needs_a_matching_cited_value(tmp_path, text):
    res = check(write(tmp_path, body_with(text)))
    assert errs(res, "does not match evidence") or errs(res, "untraced number"), (text, res.format())


def test_a1_one_id_may_cover_several_numbers_if_each_matches(tmp_path):
    assert check(write(tmp_path, body_with("Sales fell 37.2% [E1], so a 37.2% fall; -1,234 [E2] in absolute terms."))).ok
    assert check(write(tmp_path, body_with("Down 37.2% and 1,234 [E1, E2]."))).ok


# ---- A2: where numbers hide
@pytest.mark.parametrize("text", [
    "## Heading 99.9",
    "### 12 monkeys",
    "**Bold 88.8** claim.",
    "> quoted 77.7 text",
    "[link 66.6](docs/x.md)",
    "See [here](https://x.example/p?id=4455).",
    "<!-- 777 hidden -->",
    "Use `top 99999` here.",
    "Use `37.2` here.",
    "```\n42 and 43\n```",
    "Sales were thirty-seven percent lower.",
    "There were two hundred and five customers.",
    "About ninety-nine items.",
    "Sales were N4000 here.",
    "Sales were approx.4000 here.",
    "Sales were x/4000 here.",
    "Sales were 10-12 here.",
    "Sales were 2.5-3.0 here.",
])
def test_a2_hidden_numbers_are_flagged(tmp_path, text):
    res = check(write(tmp_path, body_with(text)))
    assert not res.ok and (errs(res, "untraced number") or errs(res, "spelled-out")), (text, res.format())


def test_a2_range_checks_both_numbers(tmp_path):
    res = check(write(tmp_path, body_with("Sales fell 37.2-99.9 [E1].")))
    assert errs(res, "'99.9'") and not errs(res, "'37.2'")


def test_a2_front_matter_title_and_question_are_scanned(tmp_path):
    assert errs(check(write(tmp_path, title="Sales fell 55 percent")), "title")
    assert errs(check(write(tmp_path, question="Why did 4321 customers leave?")), "question")


def test_a2_unclosed_fence_is_an_error(tmp_path):
    res = check(write(tmp_path, body_with("```\nsome code\nnever closed")))
    assert errs(res, "unclosed code fence")


def test_a2_exempt_code_blocks_opt_out_warns(tmp_path):
    res = check(write(tmp_path, body_with("```\nunseen 31337\n```"), exempt_code_blocks=True))
    assert res.ok and any("exempt_code_blocks" in w for w in res.warnings), res.format()
    assert errs(check(write(tmp_path, body_with("```\nunseen 31337\n```"))), "untraced number")


def test_a2_identifier_code_spans_and_labels_stay_exempt(tmp_path):
    res = check(write(tmp_path, body_with("Use `analyze_rca` and `p1`, `top5_items`, `list_alerts(\"2020-04-05\")` for alert A5.")))
    assert res.ok, res.format()


# ---- A3: tighter label exemptions
@pytest.mark.parametrize("text", [
    "Ages <25, 25-34, 35-44, 45-54 and 55+.",
    "Looking at the top 1, top 5 and top 10 lists.",
    "The mapping is 1 = Store and 2 = Online, MAP at 12, MAP@12, k=12.",
    "- Step 3: compare the weeks.",
    "- Branch 2 of the tree.",
    "| (All) | 100% |",
    "In 2020 the plan held.",
])
def test_a3_real_labels_stay_exempt(tmp_path, text):
    res = check(write(tmp_path, body_with(text)))
    assert res.ok, (text, res.format())


@pytest.mark.parametrize("text", [
    "Ages 26-33 matter.",
    "Ages 20-30 matter.",
    "Take the top 7 lists.",
    "Take the top 12 lists.",
    "Shares are 100% here.",
    "Sales hit 100%.",
    "We see branch 4 and step 9 in prose.",
    "Use level 3 in prose.",
    "k=7 and MAP at 5 appear.",
    "There were 2020 customers.",
    "There were 2020 units sold.",
    "There were 2,020 items.",
    "Sales reached 2019%.",
])
def test_a3_loose_labels_are_flagged(tmp_path, text):
    res = check(write(tmp_path, body_with(text)))
    assert errs(res, "untraced number"), (text, res.format())


# ---- A4: tolerance and scale
def test_a4_tolerance_is_absolute_only(tmp_path):
    ev = meta()["evidence"]
    ev[1].update(value=-1234.0, tolerance=0.05)
    big = {**RESULT, "total_change": {"pct": -0.372, "abs": -1234.0 * 1.04}}          # 4% drift: 49 absolute
    assert errs(check(write(tmp_path, evidence=ev), tools={"analyze_rca": lambda **a: big}), "value changed")


@pytest.mark.parametrize("tol", ["abc", [1], -1, 0.5, float("nan"), True])
def test_a4_bad_tolerance_is_a_clean_validation_error(tmp_path, tol):
    ev = evid(tolerance=tol)
    res = check(write(tmp_path, evidence=ev))
    assert errs(res, "invalid tolerance"), (tol, res.format())


@pytest.mark.parametrize("scale", [7, "100", 0, -100, 10, True])
def test_a4_bad_scale_is_invalid(tmp_path, scale):
    res = check(write(tmp_path, evidence=evid(scale=scale)))
    assert errs(res, "invalid scale"), (scale, res.format())


@pytest.mark.parametrize("scale", [1, 100, 0.01, 1000])
def test_a4_allowed_scales(tmp_path, scale):
    assert not errs(check(write(tmp_path, evidence=evid(scale=scale, display=None))), "invalid scale")


# ---- A5: tie the claim to the evidence
def test_a5_non_numeric_value_is_an_error(tmp_path):
    res = check(write(tmp_path, evidence=evid(value="n/a")))
    assert errs(res, "value must be numeric")


def test_a5_tool_must_be_an_mcp_tool_statically(tmp_path):
    ev = evid(tool="os.system")
    assert errs(check(write(tmp_path, evidence=ev), rerun=False), "unknown tool 'os.system'")


def test_a5_unaccepted_args_are_errors(tmp_path):
    def strict(metric, p1, p2):
        return RESULT

    ev = evid()
    ev[0]["args"] = {"metric": "sales", "p1": "a", "p2": "b", "evil": 1}
    ev[1]["args"] = {"metric": "sales", "p1": "a", "p2": "b", "require_certified": False}
    res = check(write(tmp_path, evidence=ev), tools={"analyze_rca": strict})
    assert errs(res, "evidence E1") and errs(res, "does not accept")
    assert errs(res, "require_certified")


def test_a5_path_must_be_a_numeric_leaf(tmp_path):
    ev = evid(path="rows[k=Store].k", value=2.5)
    assert errs(check(write(tmp_path, evidence=ev)), "numeric leaf")
    ev = evid(path="rows", value=2.5)
    assert errs(check(write(tmp_path, evidence=ev)), "numeric leaf")


def test_a5_sentence_metric_not_in_evidence_is_flagged(tmp_path):
    metrics = {"sales": "Sales", "active_customers": "Active customers"}
    res = check(write(tmp_path, BODY.replace("Sales fell 37.2% [E1]", "Active customers fell 37.2% [E1]")), metrics=metrics)
    assert any("evidence does not mention active_customers" in w for w in res.warnings), res.format()
    assert res.ok                                                                  # warning level
    res = check(write(tmp_path), metrics=metrics)
    assert not any("does not mention" in w for w in res.warnings), res.format()


# ---- A6: the human gate
def test_a6_review_writes_hash_and_edit_after_review_invalidates(tmp_path):
    p = write(tmp_path)
    R.set_status(p, "reviewed", "Dana Lee")
    m = R.parse_report(p).meta
    assert re.fullmatch(r"[0-9a-f]{64}", str(m["content_hash"])) and m["reviewed_at"]
    assert check(p).ok
    p.write_text(p.read_text(encoding="utf-8").replace("a big drop", "a huge drop"), encoding="utf-8")
    assert errs(check(p), "content changed after review")
    with pytest.raises(R.ReportError, match="passing pre-check"):
        R.set_status(p, "published", "Dana Lee", tools=TOOLS, target="sample")


def test_a6_evidence_edit_after_review_invalidates(tmp_path):
    p = write(tmp_path)
    R.set_status(p, "reviewed", "Dana Lee")
    p.write_text(p.read_text(encoding="utf-8").replace("-1234.0", "-1200.0"), encoding="utf-8")
    assert errs(check(p), "content changed after review")


def test_a6_reviewed_needs_reviewed_at_and_hash(tmp_path):
    res = check(write(tmp_path, status="reviewed", reviewer="Dana Lee"))
    assert errs(res, "reviewed_at") and errs(res, "content_hash")


def test_a6_publish_without_rerun_is_refused(tmp_path):
    p = write(tmp_path)
    R.set_status(p, "reviewed", "Dana Lee")
    with pytest.raises(R.ReportError, match="re-run"):
        R.set_status(p, "published", "Dana Lee", rerun=False, tools=TOOLS, target="sample")
    assert R.main(["review", str(p), "--reviewer", "Dana Lee", "--publish", "--no-rerun"]) == 1
    assert R.parse_report(p).meta["status"] == "reviewed"


@pytest.mark.parametrize("name", ["Gemini", "copilot", "LLM", "Assistant", "a", "1", "42", "gpt 4", "Bot", "x-agent"])
def test_a6_tool_and_model_names_refused(name):
    with pytest.raises(R.ReportError):
        R.validate_reviewer(name)


@pytest.mark.parametrize("name", ["Dana Lee", "Aiden Cho", "Al", "Kim"])
def test_a6_human_names_accepted(name):
    assert R.validate_reviewer(name) == name
