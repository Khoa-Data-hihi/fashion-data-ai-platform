"""Review desk backend: parse, pre-check, list and review the agent-written reports under `docs/reports/`.

Report contract (docs/design.md 13.4, docs/reports/README.md): YAML front matter + a markdown body. Each `evidence` entry names a tool
call (`tool`, `args`, `path`, numeric `value`, optional `display`, `scale`, `tolerance`); the pre-check RE-RUNS it and
compares the returned value with the report. THE NUMBER RULE: every non-exempt number in a sentence, list item, table
row, heading, blockquote, comment, link, code block or the front matter `title`/`question` must equal (after `scale` and
display rounding) the value of an evidence id cited in THAT unit; spelled-out numbers are refused. Exempt are only exact
labels (ISO weeks, dates, BR05/Q12/E1/W10/A5, real age bands, top 1/5/10, `(All)` 100%, MAP@12, `1 = Store`, years not
followed by a unit word, step/branch labels at the start of a list item, digits inside identifiers in code spans).
Fenced code is scanned too; a report may opt out with `exempt_code_blocks: true` (the checker then warns).
`tolerance` is ABSOLUTE and at most max(1e-6, 1% of |value|); `scale` is one of 1, 100, 0.01, 1000.

Human gate (what it guarantees, and what it does NOT). `set_status` / the CLI `review` command are NOT exposed as MCP
tools, so an agent calling MCP tools cannot move a report forward. `review` allows draft -> reviewed -> published, refuses
agent-like reviewer names, writes `reviewer`, `reviewed_at` and a SHA-256 `content_hash` of body + evidence; the pre-check
of a `reviewed`/`published` report fails with 'content changed after review' when the body or evidence differ from that
hash; publishing needs a passing pre-check WITH the evidence re-run (`--no-rerun` is refused for publishing).
It does NOT authenticate anyone: an agent (or person) with file access can edit the file, type a human name, or
recompute the hash by hand. It is a tripwire against accidental and silent changes after review, not a security boundary;
the real control is that a person reads the report and the git history shows who committed the status change.
CLI: `uv run python -m fdp_mcp.reports check <file>|--all | list | review <file> --reviewer NAME [--publish]`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import inspect
import itertools
import json
import math
import os
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .paths import PathError, get_path

STATUSES = ("draft", "reviewed", "published")
TRANSITIONS = {"draft": "reviewed", "reviewed": "published"}
REQUIRED_KEYS = ("title", "question", "skill", "created", "data_through", "generated_by", "status", "evidence")
EVIDENCE_KEYS = ("id", "tool", "args", "path", "value")
DEFAULT_TOLERANCE = 1e-6
CHANNEL_WORDS = ("sales_channel", "online", "store")
AGENT_NAME_TOKENS = {"claude", "agent", "ai", "bot", "assistant", "llm", "gpt", "gemini", "copilot", "anthropic", "system",
                     "auto", "automation"}
ALLOWED_SCALES = (1, 100, 0.01, 1000)
HIDDEN_ARGS = ("require_certified", "ctx")             # Python-only tool arguments: never part of evidence

ToolRegistry = Mapping[str, Callable[..., Any]]


class ReportError(ValueError):
    """The file is not a readable report (no front matter, bad YAML, ...)."""


# ------------------------------------------------------------------------------------------ parsing
@dataclass
class Report:
    path: Path
    meta: dict[str, Any]
    body: str
    body_line: int                      # 1-based file line of the first body line
    front_text: str = ""

    @property
    def evidence(self) -> list[dict[str, Any]]:
        ev = self.meta.get("evidence")
        return [e for e in ev if isinstance(e, dict)] if isinstance(ev, list) else []


_FM = re.compile(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def parse_report(path: str | Path) -> Report:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReportError(f"cannot read {p}: {exc}") from exc
    m = _FM.match(text)
    if not m:
        raise ReportError("no YAML front matter: the file must start with a '---' block")
    try:
        meta = yaml.safe_load(m.group(1))
    except yaml.YAMLError as exc:
        raise ReportError(f"front matter is not valid YAML: {exc}") from exc
    if not isinstance(meta, dict):
        raise ReportError("front matter must be a YAML mapping")
    return Report(p, meta, text[m.end():], text[:m.end()].count("\n") + 1, m.group(1))


# ------------------------------------------------------------------------------------------ text analysis
_REF = re.compile(r"\[(E\d+(?:\s*[,;]\s*E\d+)*)\]")
_LEAD_REFS = re.compile(r"^\s*(?:\[E\d+(?:\s*[,;]\s*E\d+)*\][\s,;]*)+")
_LIST_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+")
_CODE_SPAN = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_FENCE = re.compile(r"^(```+|~~~+)")
# A number: optional sign (only when not glued to a word/closing bracket, so "10-12" is two numbers), thousands groups
# or a plain integer/decimal. NOT preceded by a digit (or digit + '.'), but glued letters ARE allowed: `N4000` is a number.
_NUM = re.compile(r"(?<!\d)(?<!\d\.)(?:(?<![\w)\]])[-+\u2212])?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
_YEAR_UNITS = frozenset(("customers", "customer", "units", "unit", "articles", "article", "items", "item", "visits", "visit",
                         "sales", "rows", "row", "transactions", "transaction", "orders", "order", "products", "product", "%"))
# Labels, not measurements. Each pattern is exact on purpose (README/skills use exactly these forms).
AGE_BANDS = ("<25", "25-34", "35-44", "45-54", "55+")             # dbt_project.yml var age_bands (BR07)
_LABELS = re.compile(
    r"\d{4}-W\d{2}|\d{4}-\d{2}-\d{2}|\d{4}-\d{2}(?![\d-])"                        # ISO weeks, dates, months
    r"|\b(?:BR|Q|E|W|A)\d+\b|\bp[12]\b"                                           # BR05, Q12, E1, W10, alert rule A5, p1/p2
    r"|(?<![\w.,-])(?:<\s?25|25-34|35-44|45-54)(?!\d)(?![.,]\d)|(?<![\w.,-])55\+(?!\d)"       # the real age bands only
    r"|(?i:\btop[\s-]+(?:10|5|1))(?!\d)(?![.,]\d)\s*%?"                          # top 1 / top 5 / top 10
    r"|\(All\)[\s|]*100\s*%|100\s*%\s*\(All\)"                                    # the (All) row's 100%
    r"|\bMAP\s*(?:@|at)\s*12(?!\d)|@12(?!\d)|\bk\s*=\s*12(?!\d)"                  # MAP@12, MAP at 12, k=12
    r"|\b1\s*=\s*Store\b|\b2\s*=\s*Online\b")                                     # BR05 code values
_STEP_LABEL = re.compile(r"(?i)^(?:steps?|branch(?:es)?|level|part)\s+\d+\b")       # only at the start of a list item
_ONES = "zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_SPELLED = re.compile(rf"(?i)\b(?:(?:{_TENS})(?:[- ](?:{_ONES}))?|{_ONES}|hundred|thousand|million|billion)\b")
_ONE_IDIOM = re.compile(r"(?i)\b(?:no|the|which|each|every|any|this|that|another|only)\s+one\b"
                        r"|\bone\s+(?:of|another|or|more|can|could|should|would|may|must|might|is|was|has|will|that|who|which)\b")


def _blank(text: str, pattern: re.Pattern[str]) -> str:
    return pattern.sub(lambda m: " " * len(m.group(0)), text)


def _ids(group: str) -> list[str]:
    return re.findall(r"E\d+", group)


def refs_in(text: str) -> list[str]:
    """Evidence ids cited anywhere in `text`."""
    return [i for m in _REF.finditer(text) for i in _ids(m.group(1))]


@dataclass
class Sentence:
    text: str
    line: int
    refs: list[str]
    start_line_offsets: list[tuple[int, int]]       # (char offset in text, file line)
    where: str = "body"                             # body | heading | table row | code block | front matter <key>
    whole_code: bool = False                        # a line of a fenced code block

    def line_at(self, offset: int) -> int:
        line = self.line
        for off, ln in self.start_line_offsets:
            if off <= offset:
                line = ln
        return line


def unclosed_fence_line(report: Report) -> int | None:
    """File line of a code fence that is never closed (None when every fence is closed)."""
    fence: str | None = None
    opened = 0
    for i, raw in enumerate(report.body.split("\n")):
        stripped = raw.strip()
        m = _FENCE.match(stripped)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and stripped == m.group(1):
                fence = None
        elif m:
            fence, opened = m.group(1), report.body_line + i
    return opened if fence else None


def sentences(report: Report, *, exempt_code_blocks: bool = False) -> list[Sentence]:
    """The text of a report as citation units: list items, table rows, headings, sentences, lines of code blocks, the
    front matter `title` / `question`. Comments and blockquotes are read as text. Nothing is dropped except fenced code
    when `exempt_code_blocks` (a per-report opt-out that the checker reports as a warning)."""
    units: list[tuple[str, list[tuple[int, int]], str]] = []      # (text, offsets, where)
    cur: list[str] | None = None
    cur_off: list[tuple[int, int]] = []
    cur_len = 0

    def flush() -> None:
        nonlocal cur, cur_off, cur_len
        if cur:
            units.append((" ".join(cur), cur_off, "body"))
        cur, cur_off, cur_len = None, [], 0

    def add(line: str, no: int, new: bool) -> None:
        nonlocal cur, cur_len
        if new:
            flush()
        if cur is None:
            cur = []
        cur_off.append((cur_len, no))
        cur.append(line.strip())
        cur_len += len(line.strip()) + 1

    out: list[Sentence] = []
    for key in ("title", "question"):                                           # front matter prose
        val = report.meta.get(key)
        if isinstance(val, str) and val.strip():
            m = re.search(rf"(?m)^{key}:", report.front_text)
            line = 2 + (report.front_text[:m.start()].count("\n") if m else 0)
            out.append(Sentence(val.strip(), line, refs_in(val), [(0, line)], f"front matter {key}"))

    body = re.sub(r"<!--|-->", lambda m: " " * len(m.group(0)), report.body)       # comments are read, not skipped
    fence: str | None = None
    for i, raw in enumerate(body.split("\n")):
        no = report.body_line + i
        stripped = raw.rstrip("\r").strip()
        marker = _FENCE.match(stripped)
        if fence:
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) and stripped == marker.group(1):
                fence = None
            elif stripped and not exempt_code_blocks:
                out.append(Sentence(stripped, no, [], [(0, no)], "code block", whole_code=True))
            continue
        if marker:
            flush()
            fence = marker.group(1)
            continue
        line = re.sub(r"^(\s*>)+\s?", "", raw.rstrip("\r"))                    # blockquote markers
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        head = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", stripped)
        if head:
            flush()
            units.append((head.group(1), [(0, no)], "heading"))
            continue
        if stripped.startswith("|"):
            flush()
            units.append((stripped, [(0, no)], "table row"))
            continue
        item = _LIST_ITEM.match(line)
        if item:
            first = line[item.end():]
            first = _STEP_LABEL.sub(lambda m: " " * len(m.group(0)), first.lstrip(), count=1)   # "Step 3:" label
            add(first, no, True)
        else:                                           # continuation of the paragraph / list item, or a new paragraph
            add(line, no, cur is None)
    flush()

    for text, offs, where in units:
        if where != "body":
            out.append(Sentence(text, offs[0][1], refs_in(text), offs, where))
            continue
        cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?])\s+", text)] + [len(text)]
        pieces: list[list[Any]] = []
        for a, b in itertools.pairwise(cuts):
            seg = text[a:b]
            lead = _LEAD_REFS.match(seg)
            if lead and pieces:                         # "(...). [E1]" belongs to the previous sentence
                pieces[-1][1] += " " + lead.group(0).strip()
                seg_text, a = seg[lead.end():], a + lead.end()
            else:
                seg_text = seg
            if seg_text.strip():
                pieces.append([a, seg_text])
        for a, seg_text in pieces:
            line = next((ln for off, ln in reversed(offs) if off <= a), offs[0][1])
            out.append(Sentence(seg_text, line, refs_in(seg_text), [(0, line)] + [(off - a, ln) for off, ln in offs if off > a]))
    return out


@dataclass
class NumberToken:
    text: str
    value: float
    decimals: int
    line: int
    sentence: Sentence
    percent: bool


def _code_spans(sent: Sentence) -> list[tuple[int, int]]:
    return [(0, len(sent.text))] if sent.whole_code else [m.span(2) for m in _CODE_SPAN.finditer(sent.text)]


def number_tokens(sent: Sentence) -> list[NumberToken]:
    """Numbers of a sentence that need evidence. Exempt: the label patterns of `_LABELS`, years (1900-2099, no
    thousands separator, not followed within two words by a unit word or '%'), and digits glued to an identifier INSIDE
    a code span (`top5_items`). Everything else, including prefixed (`N4000`) and range (`10-12`) numbers, is a token."""
    text = _blank(sent.text, _REF)
    text = _blank(text, _LABELS)
    spans = _code_spans(sent)
    toks = []
    for m in _NUM.finditer(text):
        raw = m.group(0)
        digits = raw.lstrip("+-\u2212")
        after = sent.text[m.end():]
        if any(a <= m.start() < b for a, b in spans):
            before_ch = text[m.start() - 1] if m.start() else " "
            after_ch = text[m.end()] if m.end() < len(text) else " "
            if before_ch.isalpha() or before_ch == "_" or after_ch.isalpha() or after_ch == "_":
                continue                                # part of an identifier in code
        if re.fullmatch(r"(?:19|20)\d{2}", digits) and 1900 <= int(digits) <= 2099:
            nxt = re.findall(r"%|[A-Za-z]+", after[:60])[:2]
            if not any(w.lower() in _YEAR_UNITS for w in nxt) and not after.lstrip().startswith("["):
                continue                                # a year
        clean = digits.replace(",", "")
        val = float(clean) * (-1 if raw[0] in "-\u2212" else 1)
        dec = len(clean.split(".")[1]) if "." in clean else 0
        toks.append(NumberToken(raw, val, dec, sent.line_at(m.start()), sent, after[:1] == "%"))
    return toks


def spelled_numbers(sent: Sentence) -> list[str]:
    """Spelled-out numbers ('thirty-seven', 'two hundred', 'percent' words are covered by their number words) in prose."""
    text = _blank(sent.text, _REF)
    for a, b in _code_spans(sent):
        text = text[:a] + " " * (b - a) + text[b:]
    text = _blank(text, _ONE_IDIOM) if not sent.whole_code else text
    return [m.group(0) for m in _SPELLED.finditer(text)]


# ------------------------------------------------------------------------------------------ result
@dataclass
class Result:
    path: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    evidence_checked: int = 0
    reran: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        state = "PASS" if self.ok else "FAIL"
        return (f"{state}: {len(self.errors)} error(s), {len(self.warnings)} warning(s), "
                f"{self.evidence_checked} evidence entr{'y' if self.evidence_checked == 1 else 'ies'} "
                f"{'re-run' if self.reran else 'checked statically'}")

    def format(self) -> str:
        lines = [f"{self.path}: {self.summary()}"]
        lines += [f"  ERROR {e}" for e in self.errors] + [f"  warn  {w}" for w in self.warnings]
        return "\n".join(lines)


# ------------------------------------------------------------------------------------------ checks
def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _scale_ok(scale: Any) -> bool:
    return _num(scale) and any(scale == s for s in ALLOWED_SCALES)


def _candidates(value: float, scale: Any) -> list[float]:
    """What the body may show for an evidence value: value * scale (scale 1 when absent)."""
    return [value * (scale if _scale_ok(scale) else 1)]


def _matches(token: float, dec: int, cands: list[float]) -> bool:
    half = 0.5 * 10 ** (-dec) + 1e-9
    return any(abs(abs(token) - abs(c)) <= half for c in cands)


def tolerance_cap(value: float) -> float:
    """The largest tolerance an entry may declare: 1% of |value|, but at least 1e-6."""
    return max(DEFAULT_TOLERANCE, 0.01 * abs(value))


def default_tools() -> dict[str, Callable[..., Any]]:
    """The MCP tools (certified-only wrappers of fdp_mcp.server) by name: what an evidence entry may call."""
    from . import server

    return {n: getattr(server, n) for n in server.TOOL_NAMES}


@lru_cache(maxsize=1)
def default_metrics() -> dict[str, str]:
    """Metric id -> label of the semantic layer (empty when it cannot be read): used for the 'evidence does not mention'
    warning."""
    try:
        from .env import find_repo_root
        from .registry import load_specs

        return {m.id: m.label for spec in load_specs(find_repo_root() / "semantic").values() for m in spec.metrics.values()}
    except Exception:                                       # noqa: BLE001
        return {}


def default_target() -> str:
    try:
        from .env import load_settings

        return load_settings().target
    except Exception:                                       # noqa: BLE001
        return (os.environ.get("FDP_TARGET") or "sample").strip().lower()


def _agent_like(name: str) -> bool:
    toks = [t for t in re.split(r"[^a-z0-9]+", name.lower()) if t]
    return not toks or any(t in AGENT_NAME_TOKENS for t in toks)


def validate_reviewer(name: Any, generated_by: Any = None) -> str:
    """A reviewer is a person: refuse empty names, names shorter than 2 characters or without a letter, tool or model
    names as a whole word ('claude', 'gpt', 'gemini', 'copilot', 'llm', 'bot', 'agent', 'assistant', 'ai', ...) and the
    report's author. This is a name filter, NOT an identity check: anyone with a shell can type any name."""
    if not isinstance(name, str) or not name.strip():
        raise ReportError("a reviewer name is required")
    clean = name.strip()
    if len(clean) < 2 or not re.search(r"[^\W\d_]", clean):
        raise ReportError(f"reviewer {clean!r}: a name needs at least 2 characters and a letter")
    if _agent_like(clean):
        raise ReportError(f"reviewer {clean!r} looks like an agent: only a human can review a report")
    if isinstance(generated_by, str) and clean.lower() == generated_by.strip().lower():
        raise ReportError("the reviewer cannot be the report's author (generated_by)")
    return clean


def content_hash(rep: Report) -> str:
    """SHA-256 of what a reviewer signs off: the body and the evidence list (canonical JSON)."""
    ev = json.dumps(rep.meta.get("evidence"), sort_keys=True, ensure_ascii=False, default=str)
    payload = rep.body.replace("\r\n", "\n") + "\n--evidence--\n" + ev
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _accepted_args(fn: Callable[..., Any]) -> set[str] | None:
    """Keyword names a tool accepts; None when it takes **kwargs (anything)."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return None
    if any(p.kind is p.VAR_KEYWORD for p in params.values()):
        return None
    return {n for n, p in params.items() if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}


def _check_evidence_entry(e: dict[str, Any], eid: Any, res: Result, tools: ToolRegistry | None) -> None:
    value = e.get("value")
    if "value" in e and not _num(value):
        res.errors.append(f"evidence {eid}: value must be numeric (a number, not {value!r}): the report compares numbers")
    if "scale" in e and not _scale_ok(e["scale"]):
        res.errors.append(f"evidence {eid}: invalid scale {e['scale']!r}: use one of {list(ALLOWED_SCALES)}")
    if "tolerance" in e and e["tolerance"] is not None:
        tol = e["tolerance"]
        if not _num(tol) or tol < 0:
            res.errors.append(f"evidence {eid}: invalid tolerance {tol!r}: must be a number >= 0")
        elif _num(value) and tol > tolerance_cap(value) + 1e-12:
            res.errors.append(f"evidence {eid}: invalid tolerance {tol!r}: above the cap max(1e-6, 1% of |value|) = "
                              f"{tolerance_cap(value):.6g}")
    name, args = e.get("tool"), e.get("args")
    if not isinstance(name, str):
        if "tool" in e:
            res.errors.append(f"evidence {eid}: tool must be a tool name")
        return
    if tools is None:
        return
    if name not in tools:
        res.errors.append(f"evidence {eid}: unknown tool {name!r} (known: {sorted(tools)})")
        return
    if isinstance(args, dict):
        for k in args:
            if k in HIDDEN_ARGS:
                res.errors.append(f"evidence {eid}: args key {k!r} is Python-only and not allowed in evidence")
        ok = _accepted_args(tools[name])
        bad = sorted(k for k in args if ok is not None and k not in ok)
        if bad:
            res.errors.append(f"evidence {eid}: {name} does not accept args {bad} (accepted: {sorted(ok or [])})")


def _check_front_matter(rep: Report, res: Result, tools: ToolRegistry | None = None) -> None:
    meta = rep.meta
    for k in REQUIRED_KEYS:
        if k not in meta or meta[k] in (None, "", []):
            res.errors.append(f"front matter: missing or empty key '{k}'")
    if "reviewer" not in meta:
        res.errors.append("front matter: missing key 'reviewer' (use null for a draft)")
    status = meta.get("status")
    if status is not None and status not in STATUSES:
        res.errors.append(f"front matter: status {status!r} is not one of {list(STATUSES)}")
    if status in ("reviewed", "published"):
        try:
            validate_reviewer(meta.get("reviewer"), meta.get("generated_by"))
        except ReportError as exc:
            res.errors.append(f"status '{status}' without a valid reviewer: {exc}")
        if not meta.get("reviewed_at"):
            res.errors.append(f"status '{status}' without reviewed_at (written by the review command)")
        stored = meta.get("content_hash")
        if not stored:
            res.errors.append(f"status '{status}' without content_hash (written by the review command)")
        elif stored != content_hash(rep):
            res.errors.append("content changed after review: the body or the evidence no longer matches the reviewed "
                              "content_hash; have a person review it again")
    elif meta.get("reviewer") not in (None, ""):
        res.warnings.append("a draft has a reviewer set")
    if meta.get("exempt_code_blocks") is True:
        res.warnings.append("exempt_code_blocks: numbers inside fenced code blocks are NOT checked in this report")
    ev = meta.get("evidence")
    if "evidence" in meta and not isinstance(ev, list):
        res.errors.append("front matter: 'evidence' must be a list")
        return
    seen: set[str] = set()
    for n, e in enumerate(ev or [], 1):
        if not isinstance(e, dict):
            res.errors.append(f"evidence #{n}: must be a mapping")
            continue
        eid = e.get("id")
        for k in EVIDENCE_KEYS:
            if k not in e:
                res.errors.append(f"evidence {eid or '#' + str(n)}: missing key '{k}'")
        if not isinstance(eid, str) or not re.fullmatch(r"E\d+", eid):
            res.errors.append(f"evidence #{n}: id {eid!r} must look like E1, E2, ...")
        elif eid in seen:
            res.errors.append(f"evidence {eid}: duplicate id")
        else:
            seen.add(eid)
        if "args" in e and not isinstance(e["args"], dict):
            res.errors.append(f"evidence {eid}: args must be a mapping")
        _check_evidence_entry(e, eid, res, tools)


def _check_citations(rep: Report, res: Result, sents: list[Sentence]) -> None:
    known = {e.get("id") for e in rep.evidence}
    cited: dict[str, int] = {}
    for s in sents:
        for r in s.refs:
            cited.setdefault(r, s.line)
    for r, line in cited.items():
        if r not in known:
            res.errors.append(f"line {line}: citation [{r}] has no evidence entry")
    for e in rep.evidence:
        if e.get("id") not in cited:
            res.errors.append(f"evidence {e.get('id')}: defined but never cited in the body")


def _norm(text: str) -> str:
    return text.lower().replace("_", " ")


def _check_numbers(rep: Report, res: Result, sents: list[Sentence], metrics: Mapping[str, str] | None = None) -> None:
    """Every non-exempt number of a sentence / list item / table row / heading must equal (after scale and display
    rounding) a value of an evidence entry cited in THAT unit; spelled-out numbers are refused."""
    ev = {e.get("id"): e for e in rep.evidence}
    for s in sents:
        for w in spelled_numbers(s):
            res.errors.append(f"line {s.line}: spelled-out number {w!r} in {s.where}: write it in digits and cite evidence "
                              f"[E#]: {s.text.strip()[:80]!r}")
        toks = number_tokens(s)
        if not toks:
            continue
        if not s.refs:
            for t in toks:
                res.errors.append(f"line {t.line}: untraced number {t.text!r} (no [E#] in its {s.where}): {s.text.strip()[:90]!r}")
            continue
        cited = [ev[r] for r in dict.fromkeys(s.refs) if r in ev]
        cands = [c for e in cited if _num(e.get("value")) for c in _candidates(float(e["value"]), e.get("scale"))]
        for t in toks:
            if not _matches(t.value, t.decimals, cands):
                res.errors.append(f"line {t.line}: number {t.text!r} does not match evidence {list(dict.fromkeys(s.refs))} "
                                  f"(values after scale: {[round(c, 6) for c in cands]})")
        if metrics:
            blobs = [_norm(json.dumps(e.get("args"), default=str) + " " + str(e.get("path"))) for e in cited]
            text = _norm(_blank(s.text, _REF))
            for mid, label in metrics.items():
                terms = {_norm(mid)} | ({str(label).lower()} if label else set())
                if any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text) for t in terms) and not any(
                        re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", b) for t in terms for b in blobs):
                    res.warnings.append(f"line {s.line}: evidence does not mention {mid} (cited {list(dict.fromkeys(s.refs))}; "
                                        f"the claim and its evidence may be about different metrics)")


def _check_displays(rep: Report, res: Result, sents: list[Sentence]) -> None:
    for e in rep.evidence:
        disp = e.get("display")
        if disp is None:
            continue
        eid = e.get("id")
        disp = str(disp)
        if not any(eid in s.refs and disp in s.text for s in sents):
            res.errors.append(f"evidence {eid}: display {disp!r} not found in a sentence that cites [{eid}]")
        m = re.search(r"[-+\u2212]?\d[\d,]*(?:\.\d+)?", disp)
        if m and _num(e.get("value")):
            raw = m.group(0).replace(",", "")
            dec = len(raw.split(".")[1]) if "." in raw else 0
            if not _matches(float(raw.replace("\u2212", "-")), dec, _candidates(float(e["value"]), e.get("scale"))):
                res.errors.append(f"evidence {eid}: display {disp!r} is not round(value*scale) of value {e['value']!r} "
                                  f"(scale {e.get('scale')!r})")


def _check_caveats(rep: Report, res: Result, target: str | None) -> None:
    low = rep.body.lower()
    if (target or "sample") == "sample" and "synthetic" not in low:
        res.errors.append("missing the caveat that the (sample) data is synthetic: the body must contain the word 'synthetic'")
    blob = " ".join(json.dumps(e.get("args"), default=str) + " " + str(e.get("path")) for e in rep.evidence).lower()
    if any(w in blob for w in CHANNEL_WORDS) and not ("BR05" in rep.body and "assum" in low):
        res.errors.append("evidence involves the sales channel but the body lacks the BR05 caveat "
                          "(channel mapping 1=Store, 2=Online is ASSUMED): mention 'BR05' and that it is assumed")


def _rerun(rep: Report, res: Result, tools: ToolRegistry) -> None:
    res.reran = True
    cache: dict[str, Any] = {}
    through = str(rep.meta.get("data_through"))[:10]
    seen_through = False
    for e in rep.evidence:
        eid, name = e.get("id"), e.get("tool")
        if not isinstance(e.get("args"), dict) or name is None or "path" not in e:
            continue
        res.evidence_checked += 1
        if name not in tools or any(k in HIDDEN_ARGS for k in e["args"]):
            continue                                    # already reported by the static check
        key = json.dumps([name, e["args"]], sort_keys=True, default=str)
        if key not in cache:
            try:
                cache[key] = tools[name](**e["args"])
            except Exception as exc:                    # noqa: BLE001
                cache[key] = exc
        result = cache[key]
        if isinstance(result, Exception):
            res.errors.append(f"evidence {eid}: {name}({e['args']}) failed: {type(result).__name__}: {result}")
            continue
        try:
            got = get_path(result, str(e["path"]))
        except (PathError, TypeError, IndexError, KeyError) as exc:
            res.errors.append(f"evidence {eid}: path {e['path']!r} does not resolve: {exc}")
            continue
        want, tol = e.get("value"), e.get("tolerance")
        if not _num(got):
            res.errors.append(f"evidence {eid}: path {e['path']!r} does not resolve to a numeric leaf (got {type(got).__name__}: "
                              f"{str(got)[:40]!r})")
        elif _num(want) and (tol is None or (_num(tol) and tol >= 0)):
            tol = DEFAULT_TOLERANCE if tol is None else float(tol)
            if abs(got - want) > tol:                   # absolute tolerance only
                res.errors.append(f"evidence {eid}: value changed: report says {want!r}, {name} now returns {got!r} "
                                  f"(absolute tolerance {tol})")
        if isinstance(result, dict) and result.get("data_through") is not None:
            seen_through = True
            if str(result["data_through"])[:10] != through:
                res.errors.append(f"evidence {eid}: data_through {through} in the report, {result['data_through']} from {name}")
    if rep.evidence and not seen_through and res.evidence_checked:
        res.warnings.append("no re-run tool result carried data_through: it could not be compared")


def precheck(path: str | Path, *, rerun: bool = True, tools: ToolRegistry | None = None,
             target: str | None = None, metrics: Mapping[str, str] | None = None) -> Result:
    """All pre-checks of one report. `tools` injects the tool registry (tests); `rerun=False` skips the re-execution;
    `metrics` (id -> label) injects the metric catalog used for the 'evidence does not mention' warning."""
    res = Result(str(path))
    try:
        rep = parse_report(path)
    except ReportError as exc:
        res.errors.append(str(exc))
        return res
    registry: ToolRegistry | None = tools
    if registry is None:
        try:
            registry = default_tools()
        except Exception as exc:                            # noqa: BLE001
            res.warnings.append(f"tool registry unavailable ({type(exc).__name__}): tools and args not validated")
    _check_front_matter(rep, res, registry)
    sents = sentences(rep, exempt_code_blocks=rep.meta.get("exempt_code_blocks") is True)
    fence_line = unclosed_fence_line(rep)
    if fence_line is not None:
        res.errors.append(f"line {fence_line}: unclosed code fence: everything after it would be hidden from the number check")
    _check_citations(rep, res, sents)
    _check_numbers(rep, res, sents, default_metrics() if metrics is None else metrics)
    _check_displays(rep, res, sents)
    _check_caveats(rep, res, target if target is not None else default_target())
    if rerun and not any("front matter" in e or e.startswith("evidence #") for e in res.errors):
        if registry is None:
            res.errors.append("re-execution impossible: the tool registry could not be loaded")
        else:
            try:
                _rerun(rep, res, registry)
            except Exception as exc:                        # noqa: BLE001  (e.g. no warehouse)
                res.errors.append(f"re-execution impossible: {type(exc).__name__}: {exc}")
    return res


# ------------------------------------------------------------------------------------------ folder, list, review
def reports_dir() -> Path:
    env = (os.environ.get("FDP_REPORTS_DIR") or "").strip()
    if env:
        return Path(env)
    from .env import find_repo_root

    return find_repo_root() / "docs" / "reports"


def report_files(root: Path | None = None) -> list[Path]:
    d = root or reports_dir()
    return sorted(p for p in d.glob("*.md") if p.name.lower() != "readme.md") if d.is_dir() else []


def list_reports(root: Path | None = None, *, rerun: bool = False, tools: ToolRegistry | None = None,
                 target: str | None = None) -> list[dict[str, Any]]:
    """One row per report: title, skill, status, created, precheck summary (static by default; rerun=True re-executes)."""
    rows = []
    for p in report_files(root):
        try:
            meta = parse_report(p).meta
        except ReportError as exc:
            rows.append({"file": p.name, "title": None, "skill": None, "status": None, "created": None,
                         "precheck": {"ok": False, "errors": 1, "summary": f"FAIL: {exc}"}})
            continue
        r = precheck(p, rerun=rerun, tools=tools, target=target)
        rows.append({"file": p.name, "title": meta.get("title"), "skill": meta.get("skill"), "status": meta.get("status"),
                     "created": str(meta.get("created")) if meta.get("created") is not None else None,
                     "precheck": {"ok": r.ok, "errors": len(r.errors), "warnings": len(r.warnings), "summary": r.summary()}})
    return rows


def _set_line(front: str, key: str, value: str) -> str:
    line = f"{key}: {value}"
    pat = re.compile(rf"^{re.escape(key)}:.*$", re.MULTILINE)
    return pat.sub(lambda _m: line, front, count=1) if pat.search(front) else front + "\n" + line


def set_status(path: str | Path, new_status: str, reviewer: str, *, rerun: bool = True, tools: ToolRegistry | None = None,
               target: str | None = None, now: dt.datetime | None = None) -> Result:
    """HUMAN action (never an MCP tool): draft -> reviewed -> published. Writes status, reviewer, reviewed_at (set by the
    review step, kept when publishing), a SHA-256 content_hash of body + evidence (and published_at) into the front matter
    and loads the file back. Publishing needs a passing pre-check WITH the evidence re-run (`rerun=False` is refused).
    Raises ReportError on a refused transition or reviewer; returns the pre-check Result used for publishing.
    See the module docstring for what this control does and does not guarantee."""
    rep = parse_report(path)
    cur = rep.meta.get("status")
    if new_status not in STATUSES:
        raise ReportError(f"unknown status {new_status!r}; use one of {list(STATUSES)}")
    if TRANSITIONS.get(cur) != new_status:
        raise ReportError(f"transition {cur!r} -> {new_status!r} is not allowed (only draft -> reviewed -> published)")
    name = validate_reviewer(reviewer, rep.meta.get("generated_by"))
    res = Result(str(path))
    if new_status == "published":
        if not rerun:
            raise ReportError("publishing needs the evidence re-run: a static check is not enough (drop --no-rerun)")
        res = precheck(path, rerun=rerun, tools=tools, target=target)
        if not res.ok:
            raise ReportError("publishing needs a passing pre-check:\n" + res.format())
    stamp = (now or dt.datetime.now(dt.UTC)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    front = rep.front_text
    front = _set_line(front, "status", new_status)
    front = _set_line(front, "reviewer", json.dumps(name, ensure_ascii=False))
    if new_status == "reviewed" or not rep.meta.get("reviewed_at"):
        front = _set_line(front, "reviewed_at", json.dumps(stamp))
    front = _set_line(front, "content_hash", json.dumps(content_hash(rep)))
    if new_status == "published":
        front = _set_line(front, "published_at", json.dumps(stamp))
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    m = _FM.match(text)
    new_text = text[:m.start(1)] + front + text[m.end(1):]
    back = yaml.safe_load(_FM.match(new_text).group(1))                  # YAML rule: load it back before writing
    if back.get("status") != new_status or back.get("reviewer") != name or back.get("evidence") != rep.meta.get("evidence"):
        raise ReportError("internal error: the edited front matter does not load back as expected; file not changed")
    p.write_text(new_text, encoding="utf-8")
    return res


# ------------------------------------------------------------------------------------------ CLI
def _resolve(name: str) -> Path:
    p = Path(name)
    if p.is_file():
        return p
    q = reports_dir() / name
    if q.is_file():
        return q
    raise SystemExit(f"report not found: {name}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m fdp_mcp.reports", description="Review desk: pre-check and review reports.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="pre-check one report or all of them")
    c.add_argument("file", nargs="?")
    c.add_argument("--all", action="store_true")
    c.add_argument("--no-rerun", action="store_true", help="skip re-executing the evidence tool calls")
    ls = sub.add_parser("list", help="list reports with status and pre-check summary")
    ls.add_argument("--rerun", action="store_true")
    r = sub.add_parser("review", help="HUMAN: mark a report reviewed (and with --publish, published)")
    r.add_argument("file")
    r.add_argument("--reviewer", required=True, help="your name (not 'claude', 'agent', 'ai', ...)")
    r.add_argument("--publish", action="store_true")
    r.add_argument("--no-rerun", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        files = report_files() if a.all else [_resolve(a.file)] if a.file else None
        if files is None:
            ap.error("give a file or --all")
        if not files:
            print("no reports found")
            return 0
        bad = 0
        for f in files:
            res = precheck(f, rerun=not a.no_rerun)
            print(res.format())
            bad += not res.ok
        print(f"{len(files) - bad}/{len(files)} reports pass")
        return 1 if bad else 0
    if a.cmd == "list":
        rows = list_reports(rerun=a.rerun)
        for row in rows:
            print(f"{row['file']} | {row['status']} | {row['skill']} | {row['created']} | {row['title']} | "
                  f"{row['precheck']['summary']}")
        if not rows:
            print("no reports found")
        return 0
    # review
    path = _resolve(a.file)
    if a.publish and a.no_rerun:
        print("refused: publishing needs the evidence re-run; --no-rerun is only for static checks", file=sys.stderr)
        return 1
    try:
        validate_reviewer(a.reviewer)
        cur = parse_report(path).meta.get("status")
        steps = ["reviewed", "published"] if (a.publish and cur == "draft") else ["published" if a.publish else "reviewed"]
        for step in steps:
            set_status(path, step, a.reviewer, rerun=not a.no_rerun)
            print(f"{path.name}: status -> {step} by {a.reviewer.strip()}")
    except ReportError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
