"""Plain-language caveats for people reading the portal.

MCP tools return notes written for an AI agent or a developer: rule ids, function calls, `breakdown=` hints, column
names, "State this caveat in the answer.". The MCP output keeps them (agents need the detail); the portal turns every
note that reaches a person into short sentences, at the single envelope choke point (`common.envelope`):

1. a note that names a known rule or topic (BR01, BR05, synthetic sample, partial periods, non-additive rows, offline
   evaluation ...) becomes ONE sentence of `CATALOGUE` (a note may name several);
2. any other note keeps only its plain sentences: parentheses and sentences with developer hints (backticks, calls,
   `=`, snake_case names, file paths, table names, "carried in") or AI wording (agent, Claude, model) are dropped;
3. duplicates are removed, the most important come first (`PRIORITY`), at most `MAX_CAVEATS` are kept, each at most
   `MAX_LEN` characters and in sentence case.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

MAX_CAVEATS = 4
MAX_LEN = 220
NOTE_KEYS = frozenset({"note", "notes", "caveat", "caveats"})       # data fields shown to people as notes
SKIP_KEYS = frozenset({"annotations"})       # chart annotations: notes written by people in events.yml, shown as written

# key -> one plain sentence. No rule ids, no rule values (they live in semantic/business_rules.yml), no AI wording.
CATALOGUE: dict[str, str] = {
    "synthetic": "These figures come from a small synthetic sample, not the full H&M data.",
    "BR05": "Store and online are read from a channel code that is assumed and not confirmed yet.",
    "BR01": "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
    "non_additive": "Segment rows overlap or are separate views, so do not add them up; use the total row instead.",
    "partial": "Periods that are not finished yet are marked partial; do not compare them with complete periods.",
    "offline": "Recommendation quality is measured offline on one short past window, so small differences are noise.",
    "reco_baseline": "Recommendations come from simple baseline methods such as best sellers and repeat purchases.",
    "BR03": "Customers whose first purchase is before the reporting start are not counted as new, as earlier history is missing.",
    "BR04": "A visit is one customer buying on one day in one channel.",
    "BR09": "Active and lapsed customers are based on fixed purchase windows counted back from the as-of date.",
    "BR08": "Articles already selling when the data starts are left out, because their launch date is unknown.",
    "BR07": "Customers are grouped into fixed age bands; customers without an age are shown as Unknown.",
    "BR11": "A customer's preferred channel is where most of their visits happen; an even split is shown as both.",
    "BR12": "Top articles are the best sellers in the top percentile of the articles sold in the period.",
    "ratio_split": ("A change in a ratio is split into a rate effect, where a segment's own ratio moved, and a mix effect, "
                    "where its weight moved."),
    "frozen": "The data is a fixed snapshot, so today always means the as-of date.",
    "iso_week": "Weeks run from Monday to Sunday.",
    "search": "Search reads article names, attributes and descriptions only, not images.",
}
PRIORITY = list(CATALOGUE)          # the catalogue order is the importance order; plain notes come after it

_MATCH: dict[str, re.Pattern[str]] = {
    "synthetic": re.compile(r"\bsynthetic (sample|data)\b", re.IGNORECASE),
    "BR05": re.compile(r"\bBR05\b|channel mapping", re.IGNORECASE),
    "BR01": re.compile(r"\bBR01\b|price index", re.IGNORECASE),
    "non_additive": re.compile(r"never be summed|never add|never sum|do not add|not additive|non-additive", re.IGNORECASE),
    "partial": re.compile(r"partial periods?\b|periods are partial|is a partial period|partial_bucket|\bpartial \(BR06\)", re.IGNORECASE),
    "offline": re.compile(r"measured offline|offline evaluation|evaluated offline", re.IGNORECASE),
    "reco_baseline": re.compile(r"baseline recommenders?", re.IGNORECASE),
    "BR03": re.compile(r"\bBR03\b|is_new_customer_reportable"),
    "BR04": re.compile(r"\bBR04\b"),
    "BR09": re.compile(r"\bBR0[29]\b"),
    "BR08": re.compile(r"\bBR08\b|launch-censored", re.IGNORECASE),
    "BR07": re.compile(r"\bBR07\b"),
    "BR11": re.compile(r"\bBR11\b"),
    "BR12": re.compile(r"\bBR12\b"),
    "ratio_split": re.compile(r"rate effect", re.IGNORECASE),
    "frozen": re.compile(r"\bfrozen\b", re.IGNORECASE),
    "iso_week": re.compile(r"\bISO weeks?\b"),
    "search": re.compile(r"\bAttributes only\b", re.IGNORECASE),
}

_AGENT_ONLY = re.compile(r"\s*(?:To confirm:.*?)?State this caveat in the answer\.", re.DOTALL)
_DEV = re.compile(
    r"`|\(\)|=|\w\(|\[['\"]|\b[a-z][a-z0-9]*_[a-z0-9_]+\b|\b(?:gold|silver|reco|var)\.\w|\.(?:json|ya?ml|md|py)\b"
    r"|\bcarried in\b|\bdbt\b|\bmart\b|\bYAML\b|\bquery without\b|\buv run\b|/", re.IGNORECASE)
_AI = re.compile(r"\b(?:agents?|claude|llm|ai model|language model|models?)\b", re.IGNORECASE)
_PAREN = re.compile(r"\s*\(([^()]*)\)")
_RULE_REF = re.compile(r"^\s*BR\d\d\s*$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9'\"])")
_SHOUT = re.compile(r"\b[A-Z]{4,}\b")
_KEEP_CAPS = {"ISO", "MAP", "LTD", "H&M"}


def _clean_parens(text: str, allow_ai: bool) -> str:
    def repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        if _RULE_REF.match(inner) or _DEV.search(inner) or (not allow_ai and _AI.search(inner)):
            return ""
        return m.group(0)
    return _PAREN.sub(repl, text)


def _sentence_case(s: str) -> str:
    s = _SHOUT.sub(lambda m: m.group(0) if m.group(0) in _KEEP_CAPS else m.group(0).lower(), s)
    s = re.sub(r"\s+([:;,.])", r"\1", re.sub(r"\s{2,}", " ", s)).strip(" ;:,")
    if not s:
        return s
    s = s[0].upper() + s[1:]
    return s if s[-1] in ".!?" else s + "."


def plain_text(note: str, *, allow_ai: bool = False) -> str | None:
    """The plain sentences of a note that names no catalogue topic, or None when nothing plain is left.
    A note whose first sentence is a developer hint is dropped whole: what follows only makes sense with it."""
    text = _clean_parens(_AGENT_ONLY.sub("", note), allow_ai)
    kept: list[str] = []
    for i, sent in enumerate(_SENTENCE.split(text.strip())):
        if not sent or _DEV.search(sent) or (not allow_ai and _AI.search(sent)):
            if i == 0:
                return None
            continue
        sent = _sentence_case(sent)
        if sent and len(" ".join([*kept, sent])) <= MAX_LEN:
            kept.append(sent)
        elif kept:
            break
    return " ".join(kept) or None


def _translate(note: str, allow_ai: bool) -> tuple[list[str], str | None]:
    """(catalogue keys the note names, its plain text when it names none)."""
    keys = [k for k in PRIORITY if _MATCH[k].search(note)]
    if keys:
        return keys, None
    return [], plain_text(note, allow_ai=allow_ai)


def people_caveats(notes: Iterable[Any], *, allow_ai: bool = False, limit: int = MAX_CAVEATS) -> list[str]:
    """Tool and router notes -> at most `limit` short, unique sentences for people, most important first."""
    keys: set[str] = set()
    plain: list[str] = []
    for n in notes:
        if not isinstance(n, str) or not n.strip():
            continue
        found, text = _translate(n, allow_ai)
        keys.update(found)
        if text:
            plain.append(text)
    ordered = [CATALOGUE[k] for k in PRIORITY if k in keys] + plain
    return list(dict.fromkeys(ordered))[:limit]


def people_note(note: Any, *, allow_ai: bool = False) -> str | None:
    """One data note field (a string) -> one plain string (at most MAX_LEN characters), or None."""
    out = people_caveats([note], allow_ai=allow_ai, limit=2)
    if not out:
        return None
    joined = " ".join(out)
    return joined if len(joined) <= MAX_LEN else out[0]


def people_data(obj: Any, *, allow_ai: bool = False) -> Any:
    """Rewrite every note field (`NOTE_KEYS`) inside a response's data; other fields are left alone."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in SKIP_KEYS:
                out[k] = v
            elif k in NOTE_KEYS and isinstance(v, str):
                out[k] = people_note(v, allow_ai=allow_ai)
            elif k in NOTE_KEYS and isinstance(v, list) and all(isinstance(x, str) for x in v):
                out[k] = people_caveats(v, allow_ai=allow_ai)
            else:
                out[k] = people_data(v, allow_ai=allow_ai)
        return out
    if isinstance(obj, list):
        return [people_data(v, allow_ai=allow_ai) for v in obj]
    return obj
