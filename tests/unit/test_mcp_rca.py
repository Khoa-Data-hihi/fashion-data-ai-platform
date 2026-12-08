"""RCA maths (fdp_mcp.rca): pure functions with hand-computed fixtures and exactness properties. No database."""
import math
import random

import pytest
from fdp_mcp import rca as R


# ------------------------------------------------------------------------------------------ additive
def test_additive_contributions_hand_computed():
    # A 60 -> 30 (-30), B 40 -> 50 (+10): total 100 -> 80 (-20)
    r = R.additive_attribution({"A": 60, "B": 40}, {"A": 30, "B": 50})
    assert r["total_change"] == -20
    assert [i["value"] for i in r["items"]] == ["A", "B"]                      # ranked by |change|
    assert r["items"][0]["contribution"] == pytest.approx(1.5)                 # -30 / -20
    assert r["items"][1]["contribution"] == pytest.approx(-0.5)                # +10 / -20
    assert r["sum_contributions"] == pytest.approx(1.0) and r["residual"] == pytest.approx(0.0)
    assert r["explains_top1_pct"] == pytest.approx(150.0)
    assert r["explains_top3_pct"] == pytest.approx(100.0)                      # only two values: 150 - 50


def test_additive_top3_and_missing_values_count_as_zero():
    r = R.additive_attribution({"A": 10, "B": 10, "C": 10, "D": 10}, {"A": 0, "B": 5, "C": 10, "E": 5})
    ch = {i["value"]: i["change"] for i in r["items"]}
    assert ch == {"A": -10, "B": -5, "C": 0, "D": -10, "E": 5}
    assert r["total_change"] == -20 and r["sum_contributions"] == pytest.approx(1.0)
    assert r["explains_top3_pct"] == pytest.approx((10 + 10 + 5) / 20 * 100)   # A, D, then B or E (|5|)


def test_additive_residual_when_segments_do_not_cover_the_total():
    # the (All) total moved -20 but the segments only moved -15: residual 25% (e.g. overlapping distinct counts)
    r = R.additive_attribution({"A": 50, "B": 50}, {"A": 40, "B": 45}, total0=100, total1=80)
    assert r["sum_contributions"] == pytest.approx(0.75) and r["residual"] == pytest.approx(0.25)


def test_additive_zero_total_change_has_no_contributions():
    r = R.additive_attribution({"A": 5, "B": 5}, {"A": 7, "B": 3})
    assert r["total_change"] == 0 and r["items"][0]["contribution"] is None and r["residual"] is None


# ------------------------------------------------------------------------------------------ mix vs rate
def test_mix_rate_hand_computed():
    # A: n 10/d 50 (0.2) -> n 20/d 40 (0.5); B: n 45/d 50 (0.9) -> n 54/d 60 (0.9). Totals 0.55 -> 0.74.
    r = R.mix_rate({"A": 10, "B": 45}, {"A": 50, "B": 50}, {"A": 20, "B": 54}, {"A": 40, "B": 60})
    assert r["ratio_p1"] == pytest.approx(0.55) and r["ratio_p2"] == pytest.approx(0.74)
    a = next(i for i in r["items"] if i["value"] == "A")
    b = next(i for i in r["items"] if i["value"] == "B")
    assert a["rate_effect"] == pytest.approx(0.5 * (0.5 - 0.2))                 # 0.15
    assert a["mix_effect"] == pytest.approx((0.4 - 0.5) * 0.5)                  # -0.05
    assert b["rate_effect"] == pytest.approx(0.0)
    assert b["mix_effect"] == pytest.approx((0.6 - 0.5) * 0.9)                  # 0.09
    assert r["rate_effect_total"] == pytest.approx(0.15) and r["mix_effect_total"] == pytest.approx(0.04)
    assert r["delta_ratio"] == pytest.approx(0.19) and abs(r["residual"]) < 1e-12


def test_mix_rate_sums_to_delta_ratio_exactly_random_segments():
    rng = random.Random(7)
    for _ in range(200):
        n = rng.randint(2, 7)
        keys = [f"s{i}" for i in range(n)]
        d0 = {k: rng.uniform(1, 100) for k in keys}
        d1 = {k: rng.uniform(1, 100) for k in keys}
        n0 = {k: d0[k] * rng.uniform(0, 1) for k in keys}
        n1 = {k: d1[k] * rng.uniform(0, 1) for k in keys}
        r = R.mix_rate(n0, d0, n1, d1)
        total = sum(i["rate_effect"] + i["mix_effect"] for i in r["items"])
        assert total == pytest.approx(r["delta_ratio"], abs=1e-12)
        assert r["delta_ratio"] == pytest.approx(sum(n1.values()) / sum(d1.values()) - sum(n0.values()) / sum(d0.values()), abs=1e-12)


def test_mix_rate_segment_entering_or_leaving_is_pure_mix_and_still_exact():
    r = R.mix_rate({"A": 10, "B": 20}, {"A": 50, "B": 50}, {"A": 12, "C": 30}, {"A": 50, "C": 50})
    by = {i["value"]: i for i in r["items"]}
    assert by["B"]["rate_effect"] == 0 and by["B"]["mix_effect"] < 0           # leaves
    assert by["C"]["rate_effect"] == 0 and by["C"]["mix_effect"] > 0           # enters
    assert abs(r["residual"]) < 1e-12


def test_mix_rate_zero_denominator_is_refused():
    with pytest.raises(R.RcaRefusal, match="denominator"):
        R.mix_rate({"A": 1}, {"A": 0}, {"A": 1}, {"A": 5})


# ------------------------------------------------------------------------------------------ LMDI
def test_lmdi_hand_computed_single_driver_moves():
    # S = a * b: (2, 3) -> (4, 3): S 6 -> 12; only a moved, so it carries the whole +6
    r = R.lmdi({"a": 2, "b": 3}, {"a": 4, "b": 3})
    by = {d["driver"]: d["contribution"] for d in r["drivers"]}
    assert by["a"] == pytest.approx(6.0) and by["b"] == pytest.approx(0.0)
    assert r["change"] == 6 and r["sum_contributions"] == pytest.approx(6.0) and abs(r["residual"]) < 1e-12


def test_lmdi_equal_product_and_equal_values():
    r = R.lmdi({"a": 2, "b": 3}, {"a": 3, "b": 2})                              # S unchanged (6 -> 6), L(a, a) = a
    assert r["change"] == 0 and r["sum_contributions"] == pytest.approx(0.0, abs=1e-12)
    assert sum(abs(d["contribution"]) for d in r["drivers"]) > 0               # offsetting drivers, not zeros
    same = R.lmdi({"a": 2, "b": 3}, {"a": 2, "b": 3})
    assert all(d["contribution"] == 0 for d in same["drivers"]) and same["change"] == 0
    assert R.log_mean(5, 5) == 5 and R.log_mean(4.0, 4.0 * (1 + 1e-14)) == pytest.approx(4.0)


def test_lmdi_sums_exactly_for_random_drivers():
    rng = random.Random(11)
    for _ in range(200):
        k = rng.randint(2, 5)
        x0 = {f"x{i}": rng.uniform(0.01, 50) for i in range(k)}
        x1 = {f"x{i}": rng.uniform(0.01, 50) for i in range(k)}
        r = R.lmdi(x0, x1)
        assert r["sum_contributions"] == pytest.approx(math.prod(x1.values()) - math.prod(x0.values()), rel=1e-9, abs=1e-9)


def test_lmdi_refuses_zero_negative_and_missing_drivers():
    for bad in (0, -1, None, float("nan")):
        with pytest.raises(R.RcaRefusal, match="every driver above zero"):
            R.lmdi({"a": 2, "b": 3}, {"a": bad, "b": 3})
    with pytest.raises(R.RcaRefusal, match="every driver above zero"):
        R.lmdi({"a": 0, "b": 3}, {"a": 1, "b": 3})
    with pytest.raises(R.RcaRefusal, match="same drivers"):
        R.lmdi({"a": 1}, {"b": 1})


def test_sales_kpi_identity_and_lmdi_exact_on_numbers():
    """sales = active_customers x (visits/active_customers) x (units/visits) x (sales/units), checked numerically."""
    def drivers(customers, visits, units, sales):
        return {"active_customers": customers, "visits_per_customer": visits / customers,
                "items_per_visit": units / visits, "avg_item_price": sales / units}
    p0 = drivers(738, 994, 2217, 80.70165)
    p1 = drivers(576, 685, 1480, 50.66201)
    assert R.product_identity_holds(p0, 80.70165) and R.product_identity_holds(p1, 50.66201)
    assert not R.product_identity_holds(p1, 60.0)
    r = R.lmdi(p0, p1)
    assert r["sum_contributions"] == pytest.approx(50.66201 - 80.70165, abs=1e-9)
    assert all(d["contribution"] < 0 for d in r["drivers"])                     # everything fell


# ------------------------------------------------------------------------------------------ drill-down
def _fetch_factory(table):
    """table[(frozenset(filters.items()), dim)] -> (v0, v1)."""
    calls = []

    def fetch(filters, dim):
        calls.append((dict(filters), dim))
        return table[(frozenset(filters.items()), dim)]
    fetch.calls = calls
    return fetch


def test_drill_down_continues_under_the_top_value_until_depth_3():
    # level 1 channel: Store -20 of -30 (66.7% < 80%) -> level 2 under Store: Ladies -12 of -20 (60%) -> level 3 age
    table = {
        (frozenset(), "ch"): ({"Store": 60, "Online": 40}, {"Store": 40, "Online": 30}),
        (frozenset({("ch", "Store")}), "ix"): ({"Ladies": 36, "Men": 24}, {"Ladies": 24, "Men": 16}),
        (frozenset({("ch", "Store"), ("ix", "Ladies")}), "age"): ({"<25": 20, "55+": 16}, {"<25": 13, "55+": 11}),
    }
    f = _fetch_factory(table)
    res = R.drill_down(f, ["ch", "ix", "age", "never"], -30)
    assert [lv["dimension"] for lv in res["levels"]] == ["ch", "ix", "age"]
    assert f.calls[1] == ({"ch": "Store"}, "ix") and f.calls[2] == ({"ch": "Store", "ix": "Ladies"}, "age")
    assert res["levels"][0]["explains_pct"] == pytest.approx(66.67, abs=0.01)
    assert res["levels"][1]["scope_change"] == -20 and res["levels"][1]["explains_pct"] == pytest.approx(60.0)
    assert res["levels"][1]["explains_total_pct"] == pytest.approx(40.0)         # -12 of the -30 total
    assert res["levels"][2]["top_drivers"][0]["value"] == "<25"
    assert "depth reached 3" in res["stopped_because"]


def test_drill_down_stops_when_one_value_explains_80_percent():
    table = {(frozenset(), "ch"): ({"Store": 60, "Online": 40}, {"Store": 25, "Online": 45})}   # Store -35 of -30
    res = R.drill_down(_fetch_factory(table), ["ch", "ix"], -30)
    assert len(res["levels"]) == 1 and res["levels"][0]["explains_pct"] == pytest.approx(116.67, abs=0.01)
    assert "ch=Store" in res["stopped_because"] and "80%" in res["stopped_because"]


def test_drill_down_exactly_80_percent_stops_and_79_continues():
    at = {(frozenset(), "d"): ({"a": 50, "b": 50}, {"a": 42, "b": 48})}               # a: -8 of -10 = 80% exactly
    assert len(R.drill_down(_fetch_factory(at), ["d", "e"], -10)["levels"]) == 1
    below = {(frozenset(), "d"): ({"a": 50, "b": 50}, {"a": 42.1, "b": 47.9}),         # 79%: continue
             (frozenset({("d", "a")}), "e"): ({"x": 30, "y": 20}, {"x": 25, "y": 22.9})}
    assert len(R.drill_down(_fetch_factory(below), ["d", "e"], -10)["levels"]) == 2


def test_drill_down_zero_change_and_no_branches():
    table = {(frozenset(), "d"): ({"a": 5, "b": 5}, {"a": 7, "b": 3})}
    res = R.drill_down(_fetch_factory(table), ["d"], 0)
    assert "zero" in res["stopped_because"]
    assert R.drill_down(_fetch_factory({}), [], 0)["levels"] == []


# ------------------------------------------------------------------------------------------ summaries
def test_series_summary_min_max_last_largest_change():
    s = R.series_summary([("w1", 10), ("w2", 12), ("w3", 6), ("w4", 7), ("w5", None)])
    assert s["n"] == 4 and s["min"] == {"period": "w3", "value": 6.0} and s["max"] == {"period": "w2", "value": 12.0}
    assert s["last"] == {"period": "w4", "value": 7.0}
    assert s["largest_change"]["from"] == "w2" and s["largest_change"]["to"] == "w3"
    assert s["largest_change"]["change"] == -6.0 and s["largest_change"]["pct_change"] == -50.0
    assert R.series_summary([])["n"] == 0 and R.series_summary([("a", 1)])["largest_change"] is None


def test_compact_drivers_ranks_by_absolute_share():
    res = {"branches": [{"dimension": "ch", "top_drivers": [{"value": "Store", "explains_pct": 110.0},
                                                            {"value": "Online", "explains_pct": -10.0}]},
                        {"dimension": "ix", "top_drivers": [{"value": "L", "explains_pct": 50.0},
                                                            {"value": "M", "explains_pct": None}]}]}
    top = R.compact_drivers(res, 3)
    assert [(d["dimension"], d["value"]) for d in top] == [("ch", "Store"), ("ix", "L"), ("ch", "Online")]


def test_mix_rate_untied_residual_when_segments_do_not_cover_the_total():
    # both segments 2.0 -> 2.4 (delta +0.4); the total row claims +0.5 -> untied residual -0.1 and a caveat
    n0, d0, n1, d1 = {"a": 10, "b": 10}, {"a": 5, "b": 5}, {"a": 12, "b": 12}, {"a": 5, "b": 5}
    tied = R.mix_rate(n0, d0, n1, d1, total_change=0.4)
    assert tied["untied_residual"] == pytest.approx(0.0, abs=1e-12) and tied["caveat"] is None
    off = R.mix_rate(n0, d0, n1, d1, total_change=0.5)
    assert off["delta_ratio"] == pytest.approx(0.4) and off["untied_residual"] == pytest.approx(-0.1)
    assert off["caveat"] and "do not add up" in off["caveat"]
    assert R.mix_rate(n0, d0, n1, d1)["untied_residual"] is None


def test_drill_down_offsetting_segments_do_not_claim_a_fact_over_100_percent():
    # Store -35, Online +5: net -30; Store "explains" 116.7% only because Online offsets it
    table = {(frozenset(), "ch"): ({"Store": 60, "Online": 40}, {"Store": 25, "Online": 45})}
    lv = R.drill_down(_fetch_factory(table), ["ch"], -30)
    level = lv["levels"][0]
    assert level["segments_offset"] is True and level["untied_residual"] == pytest.approx(0.0)
    assert "partly offset" in level["summary"] and "explains 116" not in lv["stopped_because"]
    assert "partly offset" in lv["stopped_because"] and "top driver" in lv["stopped_because"]
    untied = R.drill_down(_fetch_factory(table), ["ch"], -25)["levels"][0]           # total row says -25, segments -30
    assert untied["untied_residual"] == pytest.approx(-5.0) and "differs from the total" in untied["summary"]
