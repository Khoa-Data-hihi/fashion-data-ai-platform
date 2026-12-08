"""apps/portal/caveats.py: tool notes become short plain sentences for people (docs/design.md section 12)."""
from __future__ import annotations

import re

import pytest

from apps.portal import caveats as C
from apps.portal import common

TOOLISH = re.compile(r"`|\(\)|=|\w\(|State this caveat|query_metrics|get_breakdown")
AI_WORDS = re.compile(r"\b(agents?|claude|model|models|llm)\b", re.IGNORECASE)

# Real notes the MCP tools and routers produce (aggregates only, no data rows).
BR05 = ("CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed: sales_channel_id 1 is Store and 2 is Online. "
        "To confirm: profile the data. State this caveat in the answer.")
BR01 = "Money values are a price index (BR01), not currency; sales are gross, net sales is not available."
NON_ADD = ("Breakdown rows by age_band must never be summed to a total: the total is the row with breakdown '(All)' "
           "(query without breakdown). Distinct counts (active_customers, visits) differ.")
RECO_ROWS = ("One row per model (carried in `keys`): there is no total row across model. Never add or average these rows; "
             "compare them with each other.")
OFFLINE_HINT = "Offline quality (MAP@12) per model and segment: query_metrics(['map_at_12'], 'validation_window', breakdown=..., domain='reco')."
SCORE = "`score` is a fused rank score, comparable only inside this customer's list."
SYNTH = ("Synthetic sample data and simple baseline recommenders, not a trained ranking model. MAP@12 is measured offline on "
         "one short hold-out window.")


@pytest.mark.parametrize("note, key", [
    (BR05, "BR05"), (BR01, "BR01"), (NON_ADD, "non_additive"), (RECO_ROWS, "non_additive"),
    ("Some periods are partial (BR06): do not compare them with complete periods without saying so.", "partial"),
    ("is_new_customer_reportable (BR03): the first purchase is on or after the reporting start date.", "BR03"),
    ("Visit = one customer on one day in one channel (BR04); visits add up across channels.", "BR04"),
    ("Customers are grouped into age bands (BR07).", "BR07"),
    ("Only complete weeks are used; launch-censored articles (BR08) are excluded by the mart.", "BR08"),
    ("Windows are read from the dbt vars: active = 90 days (BR02), lapsed = 180 days (BR09).", "BR09"),
    ("Preferred channel follows BR11.", "BR11"),
    ("Top articles follow BR12.", "BR12"),
])
def test_known_rules_map_to_one_catalogue_sentence(note, key):
    out = C.people_caveats([note])
    assert out[0] == C.CATALOGUE[key]


def test_synthetic_and_offline_come_from_one_note():
    out = C.people_caveats([SYNTH])
    assert C.CATALOGUE["synthetic"] in out and C.CATALOGUE["offline"] in out


def test_developer_hints_are_dropped():
    assert C.people_caveats([OFFLINE_HINT, SCORE]) == []
    assert C.people_caveats(["Lineage is read from warehouse/dbt/target/manifest.json and the semantic YAML."]) == []
    assert C.people_caveats(["Attributes only (no images). article_id is text. For sales or counts use query_metrics."]) == \
        [C.CATALOGUE["search"]]


def test_note_led_by_a_developer_sentence_is_dropped_whole():
    note = ("Read from the period mart because: Metric 'online_share' cannot be built from the daily mart: 'online_sales' "
            "has no daily column. Use one dimension (period mart). Daily metrics: ['lines', 'sales', 'units'].")
    assert C.people_caveats([note]) == []
    assert C.people_caveats(["Plain first sentence. Then `a hint`."]) == ["Plain first sentence."]


def test_hint_parenthesis_is_cut_but_the_sentence_kept():
    out = C.people_caveats(["Late weeks pool fewer launch cohorts (see launch_cohorts): read the right end of a curve with care."])
    assert out == ["Late weeks pool fewer launch cohorts: read the right end of a curve with care."]


def test_duplicates_removed_priority_order_and_cap():
    notes = ["Sales are a price index, not currency.", NON_ADD, NON_ADD.replace("age_band", "club_member_status"), BR01,
             "Cohorts are small: treat single cells as noisy.", BR05, SYNTH]
    out = C.people_caveats(notes)
    assert len(out) == C.MAX_CAVEATS == 4
    assert out[:4] == [C.CATALOGUE["synthetic"], C.CATALOGUE["BR05"], C.CATALOGUE["BR01"], C.CATALOGUE["non_additive"]]
    assert len(set(out)) == len(out)


def test_ai_wording_is_dropped_unless_allowed():
    text = "The answer was written by an AI model from certified tool results; check the tools called."
    assert C.people_caveats([text]) == []
    assert C.people_caveats(["The agent must say so."]) == []
    assert C.people_caveats([text], allow_ai=True) == [text]


def test_every_catalogue_sentence_is_plain_and_short():
    for key, s in C.CATALOGUE.items():
        assert len(s) <= C.MAX_LEN and not TOOLISH.search(s) and not AI_WORDS.search(s), key
        assert s[0].isupper() and s.endswith("."), key
        assert not re.search(r"\bBR\d\d\b", s), key


def test_long_plain_note_is_cut_at_a_sentence():
    long = "First plain sentence about the page. " + "Second sentence is long " * 12 + "end."
    assert C.people_caveats([long]) == ["First plain sentence about the page."]
    assert C.people_caveats(["word " * 60]) == []


def test_note_is_sentence_cased():
    assert C.people_caveats(["cohorts are small: treat single cells as NOISY."]) == ["Cohorts are small: treat single cells as noisy."]


def test_envelope_applies_the_layer_to_meta_and_data_notes():
    body = common.envelope({"kpis": [{"note": BR05}], "caveat": SYNTH, "rows": [{"title": "kept `as is`"}]},
                           [OFFLINE_HINT, BR05, BR01])
    assert body["meta"]["caveats"] == [C.CATALOGUE["BR05"], C.CATALOGUE["BR01"]]
    assert body["data"]["kpis"][0]["note"] == C.CATALOGUE["BR05"]
    assert body["data"]["caveat"] == C.people_note(SYNTH) and body["data"]["caveat"].startswith(C.CATALOGUE["synthetic"])
    assert len(body["data"]["caveat"]) <= C.MAX_LEN
    assert body["data"]["rows"][0]["title"] == "kept `as is`"          # only note fields are rewritten


def test_ask_envelope_keeps_ai_wording():
    text = "The answer was written by an AI model from certified tool results; check the tools called."
    assert common.envelope({}, [text], audience="ask")["meta"]["caveats"] == [text]
