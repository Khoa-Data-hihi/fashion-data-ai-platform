"""MAP@k family on plain Python containers (no database).

Definitions (docs/design.md section 10, Kaggle H&M style):
- AP@k = sum of precision@r over the ranks r that hit, divided by min(k, number of distinct true items).
  Each true item can hit once; duplicate predictions are dropped (first occurrence kept) before truncating to k.
- A customer with no true items has no defined AP/recall and is excluded from means (documented choice).
  A customer with true items but no predictions scores 0 and stays in the mean.
- recall@k = distinct hits in the top k / number of distinct true items (not capped at k).
- coverage = distinct articles recommended (top k lists) / articles in the catalogue.
- repurchase share = recommended items the customer bought before / recommended items (pooled).
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence

K = 12


def _top_k(predicted: Iterable[str], k: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for p in predicted:
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
        if len(out) == k:
            break
    return out


def average_precision_at_k(predicted: Iterable[str], actual: Iterable[str], k: int = K) -> float | None:
    """AP@k for one customer, or None when the customer has no true items."""
    truth = set(actual)
    if not truth:
        return None
    hits = 0
    total = 0.0
    for rank, item in enumerate(_top_k(predicted, k), start=1):
        if item in truth:
            hits += 1
            total += hits / rank
    return total / min(k, len(truth))


def recall_at_k(predicted: Iterable[str], actual: Iterable[str], k: int = K) -> float | None:
    """Recall@k for one customer, or None when the customer has no true items."""
    truth = set(actual)
    if not truth:
        return None
    return sum(1 for p in _top_k(predicted, k) if p in truth) / len(truth)


def _mean_over_truth(predictions: Mapping[str, Sequence[str]], truth: Mapping[str, Collection[str]], fn, k: int):
    vals = [v for c, t in truth.items() if (v := fn(predictions.get(c, ()), t, k)) is not None]
    return sum(vals) / len(vals) if vals else None


def map_at_k(predictions: Mapping[str, Sequence[str]], truth: Mapping[str, Collection[str]], k: int = K):
    """Mean AP@k over customers that have true items; customers without predictions count as 0."""
    return _mean_over_truth(predictions, truth, average_precision_at_k, k)


def mean_recall_at_k(predictions: Mapping[str, Sequence[str]], truth: Mapping[str, Collection[str]], k: int = K):
    """Mean recall@k over customers that have true items."""
    return _mean_over_truth(predictions, truth, recall_at_k, k)


def coverage(predictions: Mapping[str, Sequence[str]], catalogue_size: int, k: int = K) -> float:
    """Distinct recommended articles (top k per customer) over the catalogue size."""
    if catalogue_size <= 0:
        raise ValueError("catalogue_size must be positive")
    distinct: set[str] = set()
    for lst in predictions.values():
        distinct.update(_top_k(lst, k))
    return len(distinct) / catalogue_size


def repurchase_share(
    predictions: Mapping[str, Sequence[str]], history: Mapping[str, Collection[str]], k: int = K
) -> float | None:
    """Share of recommended items (pooled over customers) that the customer bought before; None if no recs."""
    rec = rep = 0
    for c, lst in predictions.items():
        past = history.get(c, ())
        items = _top_k(lst, k)
        rec += len(items)
        rep += sum(1 for i in items if i in past)
    return rep / rec if rec else None
