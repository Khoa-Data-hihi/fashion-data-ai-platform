"""Hand-computed MAP@12 family tests, written BEFORE reco/metrics.py (Phase 5 step 1).

Definitions pinned here (Kaggle H&M style):
  AP@k = sum over hit ranks r of precision@r / min(k, |distinct true items|); each true item hits once.
  Duplicate predictions are dropped (first occurrence kept) BEFORE truncating to k.
  A customer with no true items has no defined AP: excluded from the mean (documented choice).
  A customer with true items but no predictions scores 0 and stays in the mean.
"""
from __future__ import annotations

import pytest

from reco.metrics import (
    average_precision_at_k,
    coverage,
    map_at_k,
    mean_recall_at_k,
    recall_at_k,
    repurchase_share,
)


def test_ap_perfect_ranking():
    # hits at ranks 1,2,3: (1/1 + 2/2 + 3/3) / min(12, 3) = 3/3 = 1.0
    assert average_precision_at_k(["a", "b", "c"], {"a", "b", "c"}) == pytest.approx(1.0)


def test_ap_hits_at_ranks_2_and_4():
    # pred x,a,y,b ; true {a,b}: hit r2 -> 1/2, hit r4 -> 2/4 ; (0.5 + 0.5) / min(12,2) = 0.5
    assert average_precision_at_k(["x", "a", "y", "b"], {"a", "b"}) == pytest.approx(0.5)


def test_ap_denominator_is_min_k_and_true_count():
    # k=3, true has 4 items; hits at r1 (1/1) and r3 (2/3): (1 + 2/3) / min(3,4)=3 -> 5/9
    assert average_precision_at_k(["a", "x", "b"], {"a", "b", "c", "d"}, k=3) == pytest.approx(5 / 9)


def test_ap_more_than_12_true_items_perfect_top12_is_one():
    # 20 true items, 12 predictions all hit: sum of precisions = 12, denominator min(12,20)=12 -> 1.0
    true = {f"t{i}" for i in range(20)}
    pred = [f"t{i}" for i in range(12)]
    assert average_precision_at_k(pred, true) == pytest.approx(1.0)


def test_ap_fewer_than_12_true_items_one_hit():
    # one prediction, true {a,b}: precision@1 = 1, denominator min(12,2)=2 -> 0.5
    assert average_precision_at_k(["a"], {"a", "b"}) == pytest.approx(0.5)


def test_ap_duplicates_are_ignored_and_do_not_use_a_slot():
    # pred a,a,b -> dedup a,b ; true {a,b} -> (1 + 1) / 2 = 1.0 (a duplicate hit is not counted twice)
    assert average_precision_at_k(["a", "a", "b"], {"a", "b"}) == pytest.approx(1.0)
    # pred a,a,a ; true {a,b}: only one hit at rank 1 -> 1/2
    assert average_precision_at_k(["a", "a", "a"], {"a", "b"}) == pytest.approx(0.5)


def test_ap_only_first_k_predictions_count():
    # 12 misses then a hit at rank 13 -> ignored
    pred = [f"m{i}" for i in range(12)] + ["a"]
    assert average_precision_at_k(pred, {"a"}) == 0.0
    # k=2: hit at rank 2 counts: precision 1/2 / min(2,1)=1 -> 0.5
    assert average_precision_at_k(["x", "a", "b"], {"a"}, k=2) == pytest.approx(0.5)


def test_ap_empty_predictions_is_zero():
    assert average_precision_at_k([], {"a"}) == 0.0


def test_ap_no_true_items_is_undefined():
    assert average_precision_at_k(["a", "b"], set()) is None
    assert average_precision_at_k([], set()) is None


def test_ap_accepts_any_iterables():
    assert average_precision_at_k(iter(["a"]), ["a", "a"]) == pytest.approx(1.0)  # true list deduped: {a}


def test_map_mean_excludes_customers_without_true_items_and_counts_missing_as_zero():
    preds = {"c1": ["x", "a", "y", "b"], "c2": ["a"], "c4": ["z"]}
    truth = {"c1": {"a", "b"}, "c2": {"a"}, "c3": {"q"}, "c5": set()}
    # c1 = 0.5 ; c2 = 1.0 ; c3 has true items but no predictions = 0.0 ; c5 has no true items -> excluded
    # c4 has predictions but no truth entry -> excluded ; mean = (0.5 + 1 + 0) / 3 = 0.5
    assert map_at_k(preds, truth) == pytest.approx(0.5)


def test_map_empty_is_none():
    assert map_at_k({}, {}) is None
    assert map_at_k({"c": ["a"]}, {"c": set()}) is None


def test_recall_at_k():
    # pred x,a ; true {a,b}: 1 hit / 2 true = 0.5
    assert recall_at_k(["x", "a"], {"a", "b"}) == pytest.approx(0.5)
    # 12 hits out of 20 true = 0.6 (denominator is the full true set, not capped at k)
    true = {f"t{i}" for i in range(20)}
    assert recall_at_k([f"t{i}" for i in range(12)], true) == pytest.approx(0.6)
    # duplicates counted once ; hits beyond k ignored
    assert recall_at_k(["a", "a"], {"a", "b"}) == pytest.approx(0.5)
    assert recall_at_k(["m1", "m2", "a"], {"a"}, k=2) == 0.0
    assert recall_at_k(["a"], set()) is None
    assert recall_at_k([], {"a"}) == 0.0


def test_mean_recall_at_k():
    preds = {"c1": ["a", "x"], "c2": ["z"]}
    truth = {"c1": {"a", "b"}, "c2": {"q"}, "c3": set()}
    # c1 = 1/2 ; c2 = 0 ; c3 excluded -> 0.25
    assert mean_recall_at_k(preds, truth) == pytest.approx(0.25)


def test_coverage_distinct_recommended_over_catalogue():
    preds = {"c1": ["a", "b"], "c2": ["b", "c"], "c3": []}
    # distinct {a,b,c} = 3 of a catalogue of 10 -> 0.3
    assert coverage(preds, catalogue_size=10) == pytest.approx(0.3)
    # only the top-k of each list counts: k=1 -> {a,b} = 2/10
    assert coverage(preds, catalogue_size=10, k=1) == pytest.approx(0.2)
    assert coverage({}, catalogue_size=10) == 0.0
    with pytest.raises(ValueError):
        coverage(preds, catalogue_size=0)


def test_repurchase_share_is_pooled_over_recommended_items():
    preds = {"c1": ["a", "b", "c"], "c2": ["d"], "c3": []}
    history = {"c1": {"a", "b"}, "c2": set()}
    # c1: 2 of 3 are repurchases ; c2: 0 of 1 ; c3 has no recs -> pooled 2 / 4 = 0.5
    assert repurchase_share(preds, history) == pytest.approx(0.5)
    # customer absent from history = no earlier purchases
    assert repurchase_share({"x": ["a"]}, {}) == 0.0
    # duplicates dropped: c1 a,a -> one item, a repurchase
    assert repurchase_share({"c1": ["a", "a"]}, {"c1": {"a"}}) == pytest.approx(1.0)
    assert repurchase_share({}, {}) is None
