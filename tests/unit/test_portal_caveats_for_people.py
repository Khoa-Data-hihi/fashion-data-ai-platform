"""Portal responses never show instructions written for an AI agent."""
from apps.portal import common

AGENT_TEXT = ("CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed: 1 is Store, 2 is Online. "
              "To confirm: profile the data. State this caveat in the answer.")


def test_agent_only_instruction_is_removed_everywhere():
    body = common.envelope({"notes": [AGENT_TEXT], "rows": [{"note": AGENT_TEXT}]}, [AGENT_TEXT])
    text = str(body)
    assert "State this caveat" not in text and "To confirm: profile" not in text
    assert body["meta"]["caveats"] == ["Store and online are read from a channel code that is assumed and not confirmed yet."]
    assert "not confirmed" in body["data"]["notes"][0] and "CAVEAT" not in text


def test_other_text_is_left_alone():
    plain = "To confirm: check the mapping."
    assert common.envelope({"confirm_with": plain})["data"]["confirm_with"] == plain
