"""Ask AI (optional): a Claude API tool-use loop over the fdp_mcp tool functions.

* The tools are the MCP tool functions of `fdp_mcp.server` called DIRECTLY (no MCP transport). Their Anthropic
  definitions (name, description, JSON schema) are derived from the functions: docstring + type hints. `require_certified`
  and `ctx` are never exposed, so answers are certified-only by default.
* Plain request/response (no streaming), at most MAX_STEPS model calls, tool results cut to MAX_ROWS rows.
* Optional: without ANTHROPIC_API_KEY, `ask` raises AskNotConfigured and `ask_status()` says so (the portal hides the tab).
  The `anthropic` package is imported lazily, so importing this module needs neither the package nor a key.
* Limits and log: FDP_ASK_DAILY_LIMIT (default 50) counted in var/ask_counter.json by UTC date; one JSONL line per
  question in var/ask_log.jsonl (question, answer, tools with arguments, token usage, steps, latency). Never a secret.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import inspect
import json
import os
import re
import time
import types
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Any

MAX_STEPS = 8
MAX_ROWS = 300
MAX_CHARS = 60_000                 # hard cap on one serialized tool result sent to the model
MAX_QUESTION_CHARS = 2_000
MAX_TOKENS = 4_096
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_DAILY_LIMIT = 50
HIDDEN_PARAMS = frozenset({"require_certified", "ctx"})          # Python-only arguments, never shown to the model

SYSTEM_PROMPT = """You are the data assistant of a fashion analytics platform (H&M sample data). You answer business \
questions ONLY from the results of the tools you are given. You never write SQL and you never use outside knowledge for numbers.

Rules:
1. Answer only from tool results. If you have no tool result for a number, do not state it.
2. Cite the metric, the period (or date range) and the data_through date of every figure you give.
3. Money values are a PRICE INDEX, never a currency: say "price index", never write a currency name or symbol.
4. Follow the business rules. Sales are gross: there is no net sales (BR01). The channel mapping 1=Store, 2=Online \
(BR05) is ASSUMED, not confirmed: whenever an answer involves sales channel, online or store figures, include the \
caveat that the tool result returns.
5. Never add up breakdown rows. The total is the row labelled '(All)'; distinct counts (active customers, visits) \
do not add up.
6. Decline what the data cannot answer: web or app conversion and traffic, region or location, discounts, margin, \
returns, and causal claims (you may describe what changed and which segments moved, not why). Say what CAN be \
answered instead.
7. For definitions ("what does X mean", "how is X computed") call explain_metric or get_business_rules.
8. If a tool returns an error, read it and retry with the suggested fix at most once; then explain what is missing.
9. If a tool result says it was truncated, say that only the first rows were seen.
Keep answers short: the number(s), their context (period, data_through), then caveats. Plain text, no tables of raw rows."""


class AskNotConfigured(RuntimeError):
    """ANTHROPIC_API_KEY is not set (or the anthropic package is missing): Ask AI is unavailable."""


class AskLimitReached(RuntimeError):
    """The daily question limit (FDP_ASK_DAILY_LIMIT) has been used up."""


# ------------------------------------------------------------------------------------------ configuration
_ENV_LOADED = False


def _load_env() -> None:
    """Read the repo's .env once (python-dotenv, never overriding the real environment)."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    try:
        from dotenv import load_dotenv
        from fdp_mcp.env import find_repo_root

        load_dotenv(find_repo_root() / ".env", override=False)
    except Exception as exc:                            # noqa: BLE001  (no repo root / no dotenv: environment only)
        _ = exc


def _anthropic_installed() -> bool:
    try:
        return importlib.util.find_spec("anthropic") is not None
    except (ImportError, ValueError):
        return False


def is_configured() -> bool:
    """True only when the key is set AND the `anthropic` package can be imported (the tab is hidden otherwise)."""
    _load_env()
    return bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip()) and _anthropic_installed()


def model_name() -> str:
    return (os.environ.get("FDP_ASK_MODEL") or "").strip() or DEFAULT_MODEL


def daily_limit() -> int:
    raw = (os.environ.get("FDP_ASK_DAILY_LIMIT") or "").strip()
    try:
        return max(0, int(raw)) if raw else DEFAULT_DAILY_LIMIT
    except ValueError:
        return DEFAULT_DAILY_LIMIT


def _var_dir() -> Path:
    override = (os.environ.get("FDP_VAR_DIR") or "").strip()
    if override:
        return Path(override)
    from fdp_mcp.env import find_repo_root

    return find_repo_root() / "var"


def _today() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()


def used_today() -> int:
    path = _var_dir() / "ask_counter.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return int(data.get("count", 0)) if isinstance(data, dict) and data.get("date") == _today() else 0


def _bump_counter() -> int:
    d = _var_dir()
    d.mkdir(parents=True, exist_ok=True)
    count = used_today() + 1
    (d / "ask_counter.json").write_text(json.dumps({"date": _today(), "count": count}), encoding="utf-8")
    return count


def ask_status() -> dict[str, Any]:
    """FastAPI-ready: {configured, model, daily_limit, used_today}. The portal hides the tab when not configured."""
    return {"configured": is_configured(), "model": model_name(), "daily_limit": daily_limit(), "used_today": used_today()}


# ------------------------------------------------------------------------------------------ tool definitions
def default_registry() -> dict[str, Callable[..., Any]]:
    """The fdp_mcp MCP tools by name (the same functions and docstrings the MCP server registers; certified-only)."""
    from fdp_mcp import server

    return {name: getattr(server, name) for name in server.TOOL_NAMES}


def _schema_for(tp: Any) -> dict[str, Any]:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return _schema_for(args[0]) if len(args) == 1 else {"anyOf": [_schema_for(a) for a in args]}
    if origin is typing.Literal:
        return {"enum": list(typing.get_args(tp))}
    if origin in (list, tuple, set, frozenset):
        args = typing.get_args(tp)
        return {"type": "array", "items": _schema_for(args[0]) if args else {}}
    if origin is dict or tp is dict:
        return {"type": "object"}
    return {"type": {str: "string", int: "integer", float: "number", bool: "boolean", list: "array"}.get(tp, "string")}


def tool_definition(name: str, fn: Callable[..., Any]) -> dict[str, Any]:
    """Anthropic tool definition from a function: description = docstring, JSON schema = type hints."""
    try:
        hints = typing.get_type_hints(fn)
    except Exception:                                   # noqa: BLE001
        hints = {}
    props: dict[str, Any] = {}
    required: list[str] = []
    for pname, p in inspect.signature(fn).parameters.items():
        if pname in HIDDEN_PARAMS or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        props[pname] = _schema_for(hints.get(pname, str))
        if p.default is inspect.Parameter.empty:
            required.append(pname)
    return {"name": name, "description": " ".join((inspect.getdoc(fn) or name).split()),
            "input_schema": {"type": "object", "properties": props, "required": required}}


def build_tools(registry: dict[str, Callable[..., Any]]) -> list[dict[str, Any]]:
    """Tool list in registry order; the last one carries the cache breakpoint."""
    tools = [tool_definition(n, f) for n, f in registry.items()]
    if tools:
        tools[-1]["cache_control"] = {"type": "ephemeral"}      # caches tools (and the system prompt before them)
    return tools


def system_blocks() -> list[dict[str, Any]]:
    return [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]


# ------------------------------------------------------------------------------------------ results to the model
def _trim(obj: Any, max_rows: int) -> tuple[Any, bool]:
    """Depth-first copy of `obj` in which every list (at any depth) keeps at most max_rows items."""
    if isinstance(obj, list):
        cut = len(obj) > max_rows
        items = []
        for v in obj[:max_rows]:
            nv, c = _trim(v, max_rows)
            items.append(nv)
            cut = cut or c
        return items, cut
    if isinstance(obj, dict):
        cut, out = False, {}
        for k, v in obj.items():
            out[k], c = _trim(v, max_rows)
            cut = cut or c
        return out, cut
    return obj, False


def _lists(obj: Any):
    """Every (container, key) holding a list with more than one item, depth first."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, list) and len(v) > 1:
                yield obj, k
            yield from _lists(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, list) and len(v) > 1:
                yield obj, i
            yield from _lists(v)


def _clip_strings(obj: Any, limit: int) -> bool:
    changed = False
    items = obj.items() if isinstance(obj, dict) else enumerate(obj) if isinstance(obj, list) else ()
    for k, v in list(items):
        if isinstance(v, str) and len(v) > limit:
            obj[k] = v[:limit] + "..."
            changed = True
        elif isinstance(v, (dict, list)):
            changed = _clip_strings(v, limit) or changed
    return changed


def shrink_result(result: Any, max_rows: int = MAX_ROWS, max_chars: int = MAX_CHARS) -> tuple[str, bool]:
    """JSON text for the model. Lists longer than max_rows are cut at ANY depth; if the text is still longer than
    max_chars the longest list is halved (then long strings are clipped) until it fits. A cut result is wrapped as
    {"truncated": true, "note": ..., "result": ...} with the flag FIRST so the model sees it before the data.
    Returns (text, truncated); the text is always valid JSON and at most max_chars long."""
    payload, truncated = _trim(result, max_rows)
    text = json.dumps(payload, default=str, ensure_ascii=False)
    if not truncated and len(text) <= max_chars:
        return text, False
    note = f"Result cut to at most {max_rows} rows per list / {max_chars} characters: only part was seen."

    def wrap(body: Any) -> str:
        return json.dumps({"truncated": True, "note": note, "result": body}, default=str, ensure_ascii=False)

    text = wrap(payload)
    clip = 500
    while len(text) > max_chars:
        target = max(_lists(payload), key=lambda ck: len(json.dumps(ck[0][ck[1]], default=str)), default=None)
        if target is not None:
            container, key = target
            container[key] = container[key][: max(1, len(container[key]) // 2)]
        elif clip >= 20 and _clip_strings(payload, clip):
            clip //= 2
        else:
            break
        text = wrap(payload)
    if len(text) > max_chars:                                       # still too long: a clipped preview, as text
        head = json.dumps({"truncated": True, "note": note, "result_preview": ""}, ensure_ascii=False)
        budget = max(0, max_chars - len(head) - 200)
        text = json.dumps({"truncated": True, "note": note,
                           "result_preview": json.dumps(payload, default=str, ensure_ascii=False)[:budget]}, ensure_ascii=False)
    return text, True


def _execute(name: str, args: Any, registry: dict[str, Callable[..., Any]]) -> tuple[str, bool, bool]:
    """Run one tool call. Returns (text for the model, is_error, truncated). Never raises."""
    if name not in registry:
        return f"Unknown tool {name!r}. Valid tools: {sorted(registry)}.", True, False
    if not isinstance(args, dict):
        return "Tool arguments must be a JSON object.", True, False
    bad = [k for k in args if k in HIDDEN_PARAMS]
    if bad:
        return f"Arguments {bad} are not available to you; call the tool without them.", True, False
    try:
        result = registry[name](**args)
    except TypeError as exc:
        return f"Invalid arguments for {name}: {exc}", True, False
    except Exception as exc:                            # noqa: BLE001  (FdpError etc.: the message is for the model)
        return f"{type(exc).__name__}: {exc}", True, False
    text, truncated = shrink_result(result)
    return text, False, truncated


# ------------------------------------------------------------------------------------------ log
_LONG_ID = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{64}(?![0-9A-Za-z])")        # '_' may touch it, letters/digits may not
_API_KEY = re.compile(r"sk-ant-[\w-]+")


def _redact(value: Any) -> Any:
    """Shorten full customer ids (64 hex characters, any case) to 8 characters and mask API keys, in strings and nested
    arguments."""
    if isinstance(value, str):
        return _LONG_ID.sub(lambda m: m.group(0)[:8] + "...", _API_KEY.sub("[redacted-key]", value))
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _log(entry: dict[str, Any]) -> None:
    d = _var_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / "ask_log.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(_redact(entry), default=str, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------ the loop
def _make_client():
    """Real Anthropic client (the SDK reads ANTHROPIC_API_KEY). Imported lazily: the module works without the package."""
    try:
        import anthropic
    except ImportError as exc:
        raise AskNotConfigured("The 'anthropic' package is not installed: run `uv sync --extra ask`.") from exc
    return anthropic.Anthropic()


def _get(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _add_usage(total: dict[str, int], usage: Any) -> None:
    for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        total[k] = total.get(k, 0) + int(_get(usage, k, 0) or 0)


def ask(question: str, *, client: Any = None, user_scope: dict[str, list[str]] | None = None,
        registry: dict[str, Callable[..., Any]] | None = None) -> dict[str, Any]:
    """Answer one question with the Claude API and the fdp_mcp tools.

    Returns {answer, tools_called, steps, usage, model, stopped, truncated, latency_s}. `client` is injectable (tests);
    `user_scope` ({dimension: [allowed values]}) is applied to every tool call through fdp_mcp.scope.request_scope.
    Raises AskNotConfigured (no key), AskLimitReached (daily limit) or ValueError (empty question).
    """
    question = (question or "").strip()
    if not question:
        raise ValueError("The question is empty.")
    question = question[:MAX_QUESTION_CHARS]
    if client is None:
        if not (os.environ.get("ANTHROPIC_API_KEY") or "").strip() and not is_configured():
            raise AskNotConfigured("Ask AI is not configured: set ANTHROPIC_API_KEY (optional feature).")
        if not is_configured():
            raise AskNotConfigured("The 'anthropic' package is not installed: run `uv sync --extra ask`.")
        client = _make_client()
    if used_today() >= daily_limit():
        raise AskLimitReached(f"Daily limit of {daily_limit()} questions reached (FDP_ASK_DAILY_LIMIT); try again tomorrow (UTC).")

    registry = default_registry() if registry is None else registry
    tools = build_tools(registry)
    model = model_name()
    messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
    usage: dict[str, int] = {}
    called: list[dict[str, Any]] = []
    answer, stopped, any_truncated, steps = "", "max_steps", False, 0
    t0 = time.perf_counter()

    def run_tools(blocks: list[Any]) -> list[dict[str, Any]]:
        nonlocal any_truncated
        results = []
        for b in blocks:
            name, args = _get(b, "name"), _get(b, "input") or {}
            if user_scope:
                from fdp_mcp.scope import request_scope

                with request_scope(user_scope):
                    text, is_err, trunc = _execute(name, args, registry)
            else:
                text, is_err, trunc = _execute(name, args, registry)
            any_truncated = any_truncated or trunc
            called.append({"name": name, "args": args, "error": is_err, "truncated": trunc})
            res = {"type": "tool_result", "tool_use_id": _get(b, "id"), "content": text}
            if is_err:
                res["is_error"] = True
            results.append(res)
        return results

    counted = False
    try:
        for _ in range(MAX_STEPS):
            steps += 1
            resp = client.messages.create(model=model, max_tokens=MAX_TOKENS, system=system_blocks(), tools=tools,
                                          messages=messages)
            if not counted:
                _bump_counter()                         # count a question only once the API has answered it
                counted = True
            _add_usage(usage, _get(resp, "usage", {}))
            content = list(_get(resp, "content", []) or [])
            text = "\n".join(_get(b, "text", "") for b in content if _get(b, "type") == "text").strip()
            uses = [b for b in content if _get(b, "type") == "tool_use"]
            reason = _get(resp, "stop_reason")
            if reason != "tool_use" or not uses:
                if reason == "refusal":
                    answer = ("The model declined to answer this request (stop reason: refusal). Try rephrasing the "
                              "question or asking about the platform's data.") + (f"\n\n{text}" if text else "")
                else:
                    answer = text or "(The model returned no text.)"
                stopped = "end_turn" if reason in ("end_turn", "stop_sequence") else str(reason)
                break
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": run_tools(uses)})
        else:
            answer = f"Stopped after {MAX_STEPS} steps without a final answer. Try a narrower question."
    except Exception as exc:                            # API failure: log it, then let the caller see it
        _log({"ts": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "question": question, "steps": steps,
              "error": f"{type(exc).__name__}: {str(exc)[:300]}", "tools_called": called, "usage": usage,
              "latency_s": round(time.perf_counter() - t0, 3)})
        raise

    out = {"answer": answer, "tools_called": called, "steps": steps, "usage": usage, "model": model, "stopped": stopped,
           "truncated": any_truncated, "latency_s": round(time.perf_counter() - t0, 3)}
    _log({"ts": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "question": question, **out})
    return _redact(out)
