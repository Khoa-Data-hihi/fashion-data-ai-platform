"""Ask AI loop with a FAKE Anthropic client (no key, no network)."""
import json
from types import SimpleNamespace as NS

import pytest

from apps.portal import ask_ai as A

KEY = "sk-ant-SECRET-1234567890"


class FakeClient:
    """Mimics client.messages.create: replays scripted responses and records the requests."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]


def use(name, args, id_="tu_1"):
    return NS(type="tool_use", id=id_, name=name, input=args)


def reply(*blocks, stop="tool_use", inp=10, out=5):
    return NS(content=list(blocks), stop_reason=stop,
              usage=NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=3, cache_creation_input_tokens=0))


def final(text):
    return reply(NS(type="text", text=text), stop="end_turn")


def get_thing(metric: str, k: int = 3, tags: list[str] | None = None, require_certified: bool | None = None, ctx=None) -> dict:
    """Return a thing.   Second line."""
    return {"metric": metric, "k": k}


def big() -> dict:
    """Big result."""
    return {"data": [{"i": i} for i in range(1000)], "row_count": 1000}


def boom() -> dict:
    """Always fails."""
    raise ValueError("period 'X' unknown; valid: 2020-W10")


REG = {"get_thing": get_thing, "big": big, "boom": boom}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FDP_VAR_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.delenv("FDP_ASK_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("FDP_ASK_MODEL", raising=False)
    monkeypatch.setattr(A, "_ENV_LOADED", True)
    return tmp_path / "var"


def run(script, q="how much?", **kw):
    c = FakeClient(script)
    return A.ask(q, client=c, registry=REG, **kw), c


def test_import_without_anthropic_package_and_status(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert A.ask_status() == {"configured": False, "model": "claude-sonnet-5-5", "daily_limit": 50, "used_today": 0}
    with pytest.raises(A.AskNotConfigured, match="ANTHROPIC_API_KEY"):
        A.ask("q")


def test_make_client_lazy_import_error(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "anthropic":
            raise ImportError("no")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(A.AskNotConfigured, match="anthropic"):
        A._make_client()


def test_tool_use_then_answer_and_request_shape(monkeypatch):
    monkeypatch.setenv("FDP_ASK_MODEL", "claude-test")
    out, c = run([reply(use("get_thing", {"metric": "sales"})), final("Sales 100 price index, data_through 2020-09-22.")])
    assert out["answer"].startswith("Sales 100") and out["steps"] == 2 and out["stopped"] == "end_turn"
    assert out["tools_called"] == [{"name": "get_thing", "args": {"metric": "sales"}, "error": False, "truncated": False}]
    assert out["usage"]["input_tokens"] == 20 and out["usage"]["output_tokens"] == 10
    first, second = c.calls
    assert first["model"] == "claude-test" and "stream" not in first
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert first["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    result = second["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "tu_1" and json.loads(result["content"])["metric"] == "sales"


def test_loop_stops_at_max_steps():
    out, c = run([reply(use("get_thing", {"metric": "sales"}))])
    assert len(c.calls) == A.MAX_STEPS == 8 and out["stopped"] == "max_steps" and "Stopped after 8 steps" in out["answer"]


def test_tool_error_returned_to_model():
    out, c = run([reply(use("boom", {})), final("cannot")])
    res = c.calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] is True and "valid: 2020-W10" in res["content"]
    assert out["tools_called"][0]["error"] is True


def test_unknown_tool_and_bad_arguments_rejected():
    _, c = run([reply(use("drop_table", {"x": 1})), final("ok")])
    res = c.calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] and "Unknown tool 'drop_table'" in res["content"]
    _, c = run([reply(use("get_thing", {"metric": "s", "require_certified": False})), final("ok")])
    assert c.calls[1]["messages"][-1]["content"][0]["is_error"]
    _, c = run([reply(use("get_thing", {"nope": 1})), final("ok")])
    assert "Invalid arguments" in c.calls[1]["messages"][-1]["content"][0]["content"]


def test_large_results_truncated_with_flag():
    out, c = run([reply(use("big", {})), final("done")])
    payload = json.loads(c.calls[1]["messages"][-1]["content"][0]["content"])
    assert len(payload["result"]["data"]) == A.MAX_ROWS == 300 and payload["truncated"] is True
    assert out["truncated"] is True and out["tools_called"][0]["truncated"] is True
    text, trunc = A.shrink_result({"data": ["x" * 1000] * 200}, max_rows=300, max_chars=20_000)
    assert trunc and len(text) <= 20_000 and json.loads(text)["truncated"] is True
    text, trunc = A.shrink_result({"data": [1, 2, 3]})
    assert not trunc and "truncated" not in text


def test_require_certified_not_exposed():
    d = A.tool_definition("get_thing", get_thing)
    assert set(d["input_schema"]["properties"]) == {"metric", "k", "tags"} and d["input_schema"]["required"] == ["metric"]
    assert d["input_schema"]["properties"]["tags"] == {"type": "array", "items": {"type": "string"}}
    assert d["input_schema"]["properties"]["k"] == {"type": "integer"}
    assert d["description"] == "Return a thing. Second line."
    assert "require_certified" not in json.dumps(A.build_tools(REG))


def test_real_registry_tools_are_certified_only():
    reg = A.default_registry()
    assert "analyze_rca" in reg and "explain_metric" in reg
    blob = json.dumps(A.build_tools(reg))
    assert "require_certified" not in blob and '"ctx"' not in blob


def test_system_prompt_contains_rules():
    p = A.SYSTEM_PROMPT
    for needle in ("ONLY from the results", "data_through", "price index", "BR01", "BR05", "Never add up breakdown",
                   "web or app conversion", "causal", "explain_metric", "at most once"):
        assert needle in p, needle


def test_daily_limit_enforced_and_counted(monkeypatch, env):
    monkeypatch.setenv("FDP_ASK_DAILY_LIMIT", "2")
    run([final("a")]); run([final("b")])
    with pytest.raises(A.AskLimitReached, match="Daily limit of 2"):
        run([final("c")])
    assert A.ask_status()["used_today"] == 2
    data = json.loads((env / "ask_counter.json").read_text())
    assert data["count"] == 2 and data["date"] == A._today()
    (env / "ask_counter.json").write_text(json.dumps({"date": "2001-01-01", "count": 99}))
    assert A.used_today() == 0                                     # a new UTC day resets the counter


def test_log_line_written_without_secret(env):
    cid = "ab" * 32
    run([reply(use("get_thing", {"metric": cid})), final(f"answer about {cid}")], q="what about sales?")
    lines = (env / "ask_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["question"] == "what about sales?" and row["steps"] == 2 and row["usage"]["input_tokens"] == 20
    assert row["tools_called"][0]["name"] == "get_thing" and "latency_s" in row and "answer about" in row["answer"]
    assert KEY not in lines[0] and "SECRET" not in lines[0] and cid not in lines[0]       # ids shortened, no key


def test_empty_question_and_user_scope(monkeypatch):
    with pytest.raises(ValueError):
        A.ask("  ", client=FakeClient([final("x")]), registry=REG)
    from fdp_mcp.scope import current_scope
    seen = {}

    def peek() -> dict:
        """Peek."""
        seen["scope"] = current_scope()
        return {}

    A.ask("q", client=FakeClient([reply(use("peek", {})), final("x")]), registry={"peek": peek},
          user_scope={"sales_channel": ["Store"]})
    assert seen["scope"] == {"sales_channel": ("Store",)}


# ====================================================================================== Phase 6 review fixes
def test_b6_nested_lists_are_cut_and_the_flag_comes_first():
    text, trunc = A.shrink_result({"data": {"rows": [{"i": i, "pad": "x" * 20} for i in range(2000)]}})
    assert trunc and len(text) <= A.MAX_CHARS
    payload = json.loads(text)                                         # still valid JSON
    assert next(iter(payload)) == "truncated" and payload["truncated"] is True and "note" in payload
    assert 0 < len(payload["result"]["data"]["rows"]) <= A.MAX_ROWS
    assert text.startswith('{"truncated": true')                      # the model reads the flag before the data


def test_b6_deeply_nested_and_top_level_list_and_huge_strings():
    text, trunc = A.shrink_result([{"a": {"b": {"c": list(range(5000))}}}])
    assert trunc and json.loads(text)["truncated"] is True and len(text) <= A.MAX_CHARS
    text, trunc = A.shrink_result({"note": "y" * 500_000})
    assert trunc and len(text) <= A.MAX_CHARS and json.loads(text)["truncated"] is True
    text, trunc = A.shrink_result({"data": {"rows": [1, 2, 3]}})
    assert not trunc and json.loads(text) == {"data": {"rows": [1, 2, 3]}}


def test_m1_failed_api_call_does_not_burn_a_count_and_is_logged(env):
    class Boom(FakeClient):
        def create(self, **kw):
            raise RuntimeError(f"overloaded; key {KEY}")

    with pytest.raises(RuntimeError, match="overloaded"):
        A.ask("how much?", client=Boom([]), registry=REG)
    assert A.used_today() == 0
    lines = (env / "ask_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["question"] == "how much?" and "RuntimeError" in row["error"] and KEY not in lines[0]
    run([final("ok")])
    assert A.used_today() == 1                                         # a successful call is counted once


def test_m1_second_step_failure_keeps_the_count_of_the_successful_call(env):
    class Half(FakeClient):
        def create(self, **kw):
            if self.calls:
                raise RuntimeError("late failure")
            return super().create(**kw)

    with pytest.raises(RuntimeError):
        A.ask("q", client=Half([reply(use("get_thing", {"metric": "s"}))]), registry=REG)
    assert A.used_today() == 1
    assert "late failure" in (env / "ask_log.jsonl").read_text(encoding="utf-8")


def test_m2_configured_needs_the_package_too(monkeypatch):
    import importlib.util as iu
    real = iu.find_spec
    monkeypatch.setattr(iu, "find_spec", lambda name, *a, **k: None if name == "anthropic" else real(name, *a, **k))
    assert A.ask_status()["configured"] is False
    with pytest.raises(A.AskNotConfigured, match="anthropic"):
        A.ask("q")
    monkeypatch.setattr(iu, "find_spec", real)
    assert A.ask_status()["configured"] is bool(real("anthropic"))


def test_m3_redact_uppercase_hex_and_underscore_glued_ids():
    h = "".join(f"{i:02x}" for i in range(32))
    for text in (h.upper(), f"cust_{h}_x", f"id={h}.", f"{h[:32].upper()}{h[32:]}"):
        out = A._redact(text)
        assert h[8:16].lower() not in out.lower() and "..." in out, (text, out)
    assert A._redact("sk-ant-api03-SECRET_xyz and ok") == "[redacted-key] and ok"
    assert A._redact("a" * 63) == "a" * 63 and A._redact("g" * 64) == "g" * 64               # not hex ids


def test_m4_refusal_is_reported_as_such():
    out, _ = run([reply(stop="refusal")])
    assert out["stopped"] == "refusal" and "refus" in out["answer"].lower() and "no text" not in out["answer"]
    out, _ = run([reply(NS(type="text", text="I cannot help with that."), stop="refusal")])
    assert out["stopped"] == "refusal" and "I cannot help with that." in out["answer"]
