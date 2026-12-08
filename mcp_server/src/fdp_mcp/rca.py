"""Root-cause analysis maths: PURE functions (numbers in, numbers out; no database, no spec).

Four exact decompositions, each proven in tests/unit/test_mcp_rca.py:

* additive_attribution: change of a sum split by segment. contribution_i = delta_i / delta_total (signed); the
  contributions of a full partition add to 1, anything else is reported as `residual`.
* mix_rate: change of a ratio N/D split by segment, with weights w_i = D_i / D and segment ratios r_i = N_i / D_i:
      rate_i = w_i0 * (r_i1 - r_i0)        (the segment's own ratio moved, at the old weight)
      mix_i  = (w_i1 - w_i0) * r_i1        (the segment's weight moved, at the new ratio)
  rate_i + mix_i = w_i1*r_i1 - w_i0*r_i0, so the sum over segments is exactly ratio_1 - ratio_0.
* lmdi: change of a product S = x_1 * ... * x_n split by driver with the logarithmic mean
      contribution_k = L(S1, S0) * ln(x_k1 / x_k0),  L(a, b) = (a - b) / (ln a - ln b),  L(a, a) = a
  and sum_k ln(x_k1/x_k0) = ln(S1/S0), hence sum_k contribution_k = S1 - S0 exactly (needs every x > 0).
* drill_down: follow the question-tree branches; at each level report the top value and continue under it.
"""
from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

STOP_SHARE = 0.8          # "a branch explains at least 80% of the change"
MAX_DEPTH = 3             # "or depth reaches 3"
TOP_N = 5
UNTIED_TOL = 1e-6         # relative tolerance for "the segments add up to the total row"


class RcaRefusal(ValueError):
    """The decomposition cannot be computed for this input; the message says why and what to do instead."""


def _f(v: Any) -> float:
    return 0.0 if v is None else float(v)


def pct(change: float, base: float | None) -> float | None:
    """Relative change in percent, None when the base is missing or zero."""
    if base is None or base == 0:
        return None
    return change / abs(base) * 100.0


def _r(v: float | None, nd: int = 6) -> float | None:
    return None if v is None else round(float(v), nd)


# ---------------------------------------------------------------------------------------------- additive
def additive_attribution(v0: Mapping[str, Any], v1: Mapping[str, Any], total0: float | None = None,
                         total1: float | None = None) -> dict[str, Any]:
    """Split the change of a total over the values of one dimension.

    `total0`/`total1` default to the sum of the values (an exact partition); pass the metric's own total row to measure
    how well the segments cover it (`residual` = 1 - sum of contributions). Items are ranked by |change|."""
    keys = list(dict.fromkeys([*v0, *v1]))
    t0 = sum(_f(v0.get(k)) for k in keys) if total0 is None else float(total0)
    t1 = sum(_f(v1.get(k)) for k in keys) if total1 is None else float(total1)
    d_total = t1 - t0
    items = []
    for k in keys:
        a, b = _f(v0.get(k)), _f(v1.get(k))
        change = b - a
        items.append({"value": k, "p1": a, "p2": b, "change": change, "pct_change": pct(change, a),
                      "contribution": change / d_total if d_total else None})
    items.sort(key=lambda i: (-abs(i["change"]), str(i["value"])))
    out: dict[str, Any] = {"total_p1": t0, "total_p2": t1, "total_change": d_total, "items": items,
                           "sum_contributions": None, "residual": None, "explains_top1_pct": None,
                           "explains_top3_pct": None}
    if d_total:
        s = sum(i["contribution"] for i in items)
        out["sum_contributions"] = s
        out["residual"] = 1.0 - s
        out["explains_top1_pct"] = items[0]["contribution"] * 100 if items else None
        out["explains_top3_pct"] = sum(i["contribution"] for i in items[:3]) * 100 if items else None
    return out


# ---------------------------------------------------------------------------------------------- mix vs rate
def untied(residual: float, reference: float) -> bool:
    """True when `residual` (segments minus the total row) is larger than rounding noise relative to `reference`."""
    return abs(residual) > 1e-9 + UNTIED_TOL * abs(reference)


def mix_rate(num0: Mapping[str, Any], den0: Mapping[str, Any], num1: Mapping[str, Any],
             den1: Mapping[str, Any], total_change: float | None = None) -> dict[str, Any]:
    """Mix-vs-rate split of the change of N/D over segments (D must be additive across them).

    A segment absent (den = 0) in one period has no ratio there: its whole effect is mix (it enters or leaves).
    The weights are tied to the SEGMENT denominators. Pass `total_change` (the change of the ratio read from the
    metric's own total row) to check that the segments cover the total: `untied_residual = delta_ratio - total_change`
    is 0 when they do, and a `caveat` is set when it is not (the segment effects then do not add up to the total)."""
    keys = list(dict.fromkeys([*num0, *den0, *num1, *den1]))
    d0_tot = sum(_f(den0.get(k)) for k in keys)
    d1_tot = sum(_f(den1.get(k)) for k in keys)
    if d0_tot <= 0 or d1_tot <= 0:
        raise RcaRefusal("The denominator is zero in one of the periods, so the ratio is undefined there.")
    n0_tot = sum(_f(num0.get(k)) for k in keys)
    n1_tot = sum(_f(num1.get(k)) for k in keys)
    ratio0, ratio1 = n0_tot / d0_tot, n1_tot / d1_tot
    delta = ratio1 - ratio0
    items = []
    for k in keys:
        n0, d0, n1, d1 = _f(num0.get(k)), _f(den0.get(k)), _f(num1.get(k)), _f(den1.get(k))
        w0, w1 = d0 / d0_tot, d1 / d1_tot
        r0 = n0 / d0 if d0 > 0 else None
        r1 = n1 / d1 if d1 > 0 else None
        if r0 is None and r1 is None:
            rate = mix = 0.0
        elif r0 is None:                       # appears: weight w0 = 0, so (w1 - 0) * r1
            rate, mix = 0.0, w1 * r1
        elif r1 is None:                       # disappears: w1 = 0; r1 cancels, take r1 = r0
            rate, mix = 0.0, -w0 * r0
        else:
            rate, mix = w0 * (r1 - r0), (w1 - w0) * r1
        items.append({"value": k, "ratio_p1": r0, "ratio_p2": r1, "weight_p1": w0, "weight_p2": w1, "rate_effect": rate,
                      "mix_effect": mix, "effect": rate + mix, "contribution": (rate + mix) / delta if delta else None})
    items.sort(key=lambda i: (-abs(i["effect"]), str(i["value"])))
    rate_total = sum(i["rate_effect"] for i in items)
    mix_total = sum(i["mix_effect"] for i in items)
    out = {"ratio_p1": ratio0, "ratio_p2": ratio1, "delta_ratio": delta, "rate_effect_total": rate_total,
           "mix_effect_total": mix_total, "residual": delta - (rate_total + mix_total), "items": items,
           "explains_top1_pct": None, "explains_top3_pct": None, "untied_residual": None, "caveat": None}
    if total_change is not None:
        out["untied_residual"] = delta - total_change
        if untied(delta - total_change, total_change):
            out["caveat"] = (f"The segment denominators do not add up to the total row: the segments' ratio moved "
                             f"{delta:+.6g} but the total moved {total_change:+.6g} (untied residual "
                             f"{delta - total_change:+.6g}). Rate and mix effects add up to the segments' change, not the total's.")
    if delta:
        out["explains_top1_pct"] = items[0]["contribution"] * 100 if items else None
        out["explains_top3_pct"] = sum(i["contribution"] for i in items[:3]) * 100 if items else None
    return out


# ---------------------------------------------------------------------------------------------- LMDI
def log_mean(a: float, b: float) -> float:
    """L(a, b) = (a - b) / (ln a - ln b), L(a, a) = a. Both arguments must be positive."""
    if a <= 0 or b <= 0:
        raise RcaRefusal("The logarithmic mean needs positive values.")
    if a == b or abs(a - b) <= 1e-12 * max(a, b):
        return (a + b) / 2.0
    return (a - b) / (math.log(a) - math.log(b))


def lmdi(x0: Mapping[str, Any], x1: Mapping[str, Any]) -> dict[str, Any]:
    """Exact multiplicative decomposition of S = prod(x_k): contributions add up to S1 - S0 (see module docstring)."""
    names = list(x0)
    if not names or set(names) != set(x1):
        raise RcaRefusal("The same drivers are needed in both periods.")
    for name in names:
        for label, x in (("period 1", x0), ("period 2", x1)):
            v = x[name]
            if v is None or not math.isfinite(float(v)) or float(v) <= 0:
                raise RcaRefusal(f"Driver {name!r} is zero, negative or missing in {label} ({v!r}): the logarithmic "
                                 "decomposition needs every driver above zero. Use the additive segment branches instead.")
    s0 = math.prod(float(x0[n]) for n in names)
    s1 = math.prod(float(x1[n]) for n in names)
    lm = log_mean(s1, s0)
    items = []
    for n in names:
        a, b = float(x0[n]), float(x1[n])
        contribution = lm * math.log(b / a)
        items.append({"driver": n, "p1": a, "p2": b, "pct_change": pct(b - a, a), "contribution": contribution,
                      "share": contribution / (s1 - s0) if s1 != s0 else None})
    total = sum(i["contribution"] for i in items)
    return {"method": "LMDI (logarithmic-mean Divisia): exact, contributions add up to the change",
            "p1": s0, "p2": s1, "change": s1 - s0, "sum_contributions": total, "residual": (s1 - s0) - total,
            "drivers": sorted(items, key=lambda i: -abs(i["contribution"]))}


def product_identity_holds(values: Mapping[str, Any], target: float, rel_tol: float = 1e-6) -> bool:
    prod = math.prod(_f(v) for v in values.values())
    return math.isclose(prod, target, rel_tol=rel_tol, abs_tol=1e-12)


# ---------------------------------------------------------------------------------------------- drill-down
Fetch = Callable[[Mapping[str, str], str], tuple[Mapping[str, Any], Mapping[str, Any]]]


def drill_down(fetch: Fetch, branch_dims: Sequence[str], total_change: float, *, threshold: float = STOP_SHARE,
               max_depth: int = MAX_DEPTH) -> dict[str, Any]:
    """Follow `branch_dims` in order. `fetch(filters, dim)` returns the two periods' values of `dim` inside `filters`.

    Each level reports the top value of the dimension inside the current scope and, unless that value explains at least
    `threshold` of the scope's change, continues under it with the next dimension (at most `max_depth` levels)."""
    levels: list[dict[str, Any]] = []
    filters: dict[str, str] = {}
    stopped = "no branch dimension left to follow"
    for depth, dim in enumerate(branch_dims[:max_depth], start=1):
        v0, v1 = fetch(dict(filters), dim)
        att = additive_attribution(v0, v1)
        scope_change = att["total_change"]
        top = att["items"][0] if att["items"] else None
        level: dict[str, Any] = {"depth": depth, "dimension": dim, "scope": dict(filters), "scope_change": _r(scope_change),
                                 "top_drivers": [_driver(i) for i in att["items"][:3]], "explains_pct": None,
                                 "residual": _r(att["residual"])}
        levels.append(level)
        if top is None or not scope_change:
            stopped = f"the change inside {filters or 'the total'} is zero or empty at depth {depth}: nothing to drill into"
            break
        level["explains_pct"] = _r(top["contribution"] * 100, 2)
        level["explains_total_pct"] = _r(top["change"] / total_change * 100, 2) if total_change else None
        offsetting = top["contribution"] > 1 or any(i["contribution"] < 0 for i in att["items"])
        level["segments_offset"] = offsetting
        level["summary"] = (f"top driver {dim}={top['value']} explains {top['contribution'] * 100:.1f}% of the net change"
                            + ("; segments partly offset each other (shares can exceed 100%)" if offsetting else ""))
        if not filters and total_change:                      # level 1 covers the whole total: check it is tied
            resid = scope_change - total_change
            level["untied_residual"] = _r(resid, 8)
            if untied(resid, total_change):
                level["summary"] += (f"; the segments' change ({scope_change:+.6g}) differs from the total's "
                                     f"({total_change:+.6g}), so the shares are of the segments' change")
        if top["contribution"] >= threshold:
            stopped = (f"{dim}={top['value']} is the top driver with {top['contribution'] * 100:.1f}% of the net change inside "
                       f"{filters or 'the total'}" + ("; segments partly offset each other" if offsetting else "")
                       + f" (stop rule: one value explains at least {threshold * 100:.0f}%)")
            break
        filters[dim] = top["value"]
    else:
        if len(branch_dims) >= max_depth:
            stopped = f"depth reached {max_depth} (stop rule)"
    return {"levels": levels, "stopped_because": stopped}


def _driver(i: Mapping[str, Any]) -> dict[str, Any]:
    return {"value": i["value"], "p1": _r(i["p1"]), "p2": _r(i["p2"]), "change": _r(i["change"]),
            "explains_pct": _r(i["contribution"] * 100, 2) if i["contribution"] is not None else None}


def drivers_view(items: Sequence[Mapping[str, Any]], n: int = TOP_N) -> list[dict[str, Any]]:
    return [_driver(i) for i in items[:n]]


def mix_rate_view(items: Sequence[Mapping[str, Any]], n: int = TOP_N) -> list[dict[str, Any]]:
    return [{"value": i["value"], "ratio_p1": _r(i["ratio_p1"], 8), "ratio_p2": _r(i["ratio_p2"], 8),
             "weight_p1": _r(i["weight_p1"], 6), "weight_p2": _r(i["weight_p2"], 6), "rate_effect": _r(i["rate_effect"], 8),
             "mix_effect": _r(i["mix_effect"], 8), "effect": _r(i["effect"], 8),
             "explains_pct": _r(i["contribution"] * 100, 2) if i["contribution"] is not None else None}
            for i in items[:n]]


# ---------------------------------------------------------------------------------------------- series + compact cause
def series_summary(points: Sequence[tuple[str, float | None]]) -> dict[str, Any]:
    """min / max / last and the largest period-over-period change of an ordered series [(label, value)]."""
    pts = [(lab, float(v)) for lab, v in points if v is not None]
    if not pts:
        return {"n": 0, "min": None, "max": None, "last": None, "largest_change": None}
    lo = min(pts, key=lambda p: p[1])
    hi = max(pts, key=lambda p: p[1])
    best = None
    for (l0, v0), (l1, v1) in itertools.pairwise(pts):
        if best is None or abs(v1 - v0) > abs(best["change"]):
            best = {"from": l0, "to": l1, "p1": _r(v0), "p2": _r(v1), "change": v1 - v0, "pct_change": pct(v1 - v0, v0)}
    if best:
        best["change"] = _r(best["change"])
        best["pct_change"] = _r(best["pct_change"], 2)
    return {"n": len(pts), "min": {"period": lo[0], "value": _r(lo[1])}, "max": {"period": hi[0], "value": _r(hi[1])},
            "last": {"period": pts[-1][0], "value": _r(pts[-1][1])}, "largest_change": best}


def compact_drivers(result: Mapping[str, Any], n: int = 3) -> list[dict[str, Any]]:
    """Top `n` drivers over all branches of an analyze_rca result, ranked by |explains_pct|, for alert causes."""
    flat = []
    for b in result.get("branches", []):
        for d in b.get("top_drivers", []):
            if d.get("explains_pct") is not None:
                flat.append({"dimension": b["dimension"], "value": d["value"], "explains_pct": d["explains_pct"]})
    flat.sort(key=lambda d: -abs(d["explains_pct"]))
    return flat[:n]
