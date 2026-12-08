"""Ask AI tool plumbing on the real sample warehouse, with a fake Anthropic client (no key, no network)."""
import json
from types import SimpleNamespace as NS

import pytest

from apps.portal import ask_ai as A

pytestmark = pytest.mark.integration


class Fake:
    def __init__(self):
        self.calls, self.messages = [], self
        self.script = [
            NS(stop_reason="tool_use", usage=NS(input_tokens=1, output_tokens=1),
               content=[NS(type="tool_use", id="t1", name="get_business_rules", input={"topic": "BR05"}),
                        NS(type="tool_use", id="t2", name="explain_metric", input={"metric": "nope"})]),
            NS(stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1), content=[NS(type="text", text="done")]),
        ]

    def create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0)


def test_real_tools_through_the_loop(tmp_path, monkeypatch):
    monkeypatch.setenv("FDP_VAR_DIR", str(tmp_path))
    monkeypatch.setattr(A, "_ENV_LOADED", True)
    fake = Fake()
    out = A.ask("Which channel mapping is assumed?", client=fake)
    assert out["answer"] == "done"
    ok, err = fake.calls[1]["messages"][-1]["content"]
    assert "BR05" in ok["content"] and "is_error" not in ok
    assert err["is_error"] is True and "nope" in err["content"]
    names = {t["name"] for t in fake.calls[0]["tools"]}
    assert {"analyze_rca", "explain_metric", "get_business_rules"} <= names
    assert "require_certified" not in json.dumps(fake.calls[0]["tools"])
