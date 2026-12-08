"""Analysis tools: get_breakdown, get_trend, compare_periods, analyze_rca, get_question_tree.

Same shape as tools.py: validate against the semantic spec -> pure builders (sql_builders) -> read-only DuckDB -> pure
maths (rca.py) -> JSON-able dict. Domain-agnostic: dimensions, metrics, additivity and question trees come from the YAML.
"""
from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass
from typing import Any

from . import rca as R
from . import scope as scope_mod
from .registry import PERIOD_TYPES, TOTAL, QuestionTree, Spec
from .sql_builders import (
    QueryError,
    _parse_date,
    _table,
    additive_across,
    base_ids,
    build_daily_query,
    build_daily_totals_query,
    build_period_query,
    compute_ratio,
    daily_parts,
    jsonable,
    require_daily,
    resolve_dimension,
    resolve_metrics,
)
from .tools import DEFAULT_DOMAIN, Context, FdpError, _guard, caveats, get_context

MAX_DIMS = 4
MAX_ROWS = 300


# ------------------------------------------------------------------------------------------ shared helpers
@dataclass(frozen=True)
class PeriodInfo:
    label: str
    start: dt.date
    end: dt.date
    partial: bool


def refuse_no_daily_periods(spec: Spec, tool: str) -> None:
    """compare_periods / analyze_rca need comparable time periods; a no-daily domain's periods are evaluation runs."""
    if not spec.has_daily:
        raise QueryError(
            f"{tool} is not available for domain {spec.domain!r}: its periods are evaluation runs (hold-out windows), "
            "not comparable time periods, so a change between two of them is not a business change. "
            f"Use query_metrics(metrics, period_type, breakdown=<dimension>, domain={spec.domain!r}) to see which models "
            "and segments underperform (get_question_tree shows the questions to ask).")


def _norm_label(ptype: str, label: str) -> str:
    return "LTD" if ptype == "ltd" else str(label).strip().upper()


def _ptype(period_type: str, *, allow_ltd: bool) -> str:
    p = str(period_type).strip().lower()
    valid = list(PERIOD_TYPES) if allow_ltd else [t for t in PERIOD_TYPES if t != "ltd"]
    if p not in valid:
        raise QueryError(f"Unknown or unsupported period_type {period_type!r} for this tool. Valid: {valid}.")
    return p


def _resolve_periods(ctx: Context, spec: Spec, ptype: str, labels: list[str]) -> dict[str, PeriodInfo]:
    labs = [_norm_label(ptype, x) for x in labels]
    sql = (f"SELECT period_label, period_start, period_end, is_partial FROM {_table(spec.tables['periods'])} "
           f"WHERE period_type = ? AND period_label IN ({', '.join('?' * len(labs))})")
    res = ctx.db.query(sql, [ptype, *labs])
    found = {r[0]: PeriodInfo(r[0], r[1], r[2], bool(r[3])) for r in res.rows}
    missing = [lab for lab in labs if lab not in found]
    if missing:
        raise QueryError(f"Unknown {ptype} period(s) {missing}. Call list_periods(period_type={ptype!r}) for valid labels "
                         "(weeks look like '2020-W12', months like '2020-03').")
    return found


def _value(spec: Spec, metric_id: str, parts: dict[str, Any]) -> float | None:
    m = spec.metrics[metric_id]
    if m.is_ratio:
        return compute_ratio(m, parts.get(m.numerator), parts.get(m.denominator))
    v = parts.get(m.id)
    return None if v is None else float(v)


def _fetch_period(ctx: Context, spec: Spec, metric_ids: list[str], ptype: str, labels: list[str], dim_id: str | None,
                  cert: bool, flt: dict[str, list[str]] | None = None):
    """Period-mart rows -> ({label: {dimension value or '(All)': {base metric id: number}}}, {label: PeriodInfo-ish})."""
    sql, params = build_period_query(spec, metric_ids, ptype, labels, dim_id, flt, require_certified=cert)
    res = ctx.db.query(sql, params)
    if res.truncated:
        raise FdpError(f"The period mart returned more than {ctx.settings.max_rows} rows: narrow the periods.")
    chosen = resolve_metrics(spec, metric_ids, require_certified=cert)
    base = [spec.metrics[i] for i in base_ids(spec, chosen)]
    dim = resolve_dimension(spec, dim_id) if dim_id else None
    data: dict[str, dict[str, dict[str, Any]]] = {}
    meta: dict[str, dict[str, Any]] = {}
    for raw in res.rows:
        r = dict(zip(res.columns, raw, strict=True))
        lab = r["period_label"]
        data.setdefault(lab, {})[r[dim.column] if dim else TOTAL] = {b.id: r[b.column] for b in base}
        meta[lab] = {"period_start": r["period_start"], "period_end": r["period_end"], "is_partial": bool(r["is_partial"]),
                     "data_through": r["data_through"]}
    return data, meta


def _need_totals(data: dict, labels: list[str], what: str) -> None:
    for lab in labels:
        if TOTAL not in data.get(lab, {}):
            raise QueryError(f"No total row for {what} in period {lab!r}. Check the label with list_periods.")


def _rounded(v: float | None, nd: int = 6) -> float | None:
    return None if v is None else round(float(v), nd)


def _dims_list(spec: Spec, dims: Any, *, daily: bool = False, limit: int = MAX_DIMS) -> list[str]:
    raw = [dims] if isinstance(dims, str) else list(dims or [])
    out = list(dict.fromkeys(resolve_dimension(spec, d, daily=daily).id for d in raw if d != TOTAL))
    if len(out) > limit:
        raise QueryError(f"At most {limit} dimensions per call, got {len(out)}: {out}.")
    return out


def _percent_extra(spec: Spec, m, value: float | None) -> dict[str, Any]:
    return {"display": f"{value * 100:.1f}%"} if m.percent and value is not None else {}


def _chg(v1: float | None, v2: float | None) -> tuple[float | None, float | None]:
    if v1 is None or v2 is None:
        return None, None
    return v2 - v1, R.pct(v2 - v1, v1)


def _status(ctx: Context, spec: Spec, ids: list[str]) -> list[dict[str, Any]]:
    return [{"id": i, "label": spec.metrics[i].label, "unit": spec.metrics[i].unit,
             "additivity": spec.metrics[i].additivity, "status": spec.metrics[i].status} for i in ids]


def _partial_note(infos: list[PeriodInfo]) -> list[str]:
    part = [i.label for i in infos if i.partial]
    return [f"Partial periods (BR06): {part}. Do not compare them with complete periods without saying so."] if part else []


# ------------------------------------------------------------------------------------------ get_breakdown
@_guard
def get_breakdown(metric: str, period_type: str, period: str | None = None, dims: list[str] | None = None,
                  domain: str = DEFAULT_DOMAIN, *, require_certified: bool | None = None,
                  ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    require_daily(spec, "get_breakdown")
    m = resolve_metrics(spec, metric, require_certified=cert)[0]
    ptype = _ptype(period_type, allow_ltd=True)
    if ptype != "ltd" and not period:
        raise QueryError(f"period_type={ptype!r} needs `period` (a label such as '2020-W12' or '2020-03').")
    label = _norm_label(ptype, period or "LTD")
    info = _resolve_periods(ctx, spec, ptype, [label])[label]
    dim_ids = _dims_list(spec, dims)
    if not dim_ids:
        raise QueryError(f"Give at least one dimension in `dims`. Dimensions: {sorted(spec.dimensions)}.")
    notes = caveats(ctx, spec, [m.id], dim_ids) + _partial_note([info])
    rows: list[dict[str, Any]] = []
    truncated = False
    if len(dim_ids) == 1:
        source = "period mart (exact: distinct counts and ratios are stored per value)"
        _bd, flt = scope_mod.enforce_period(spec, dim_ids[0], None)
        data, _ = _fetch_period(ctx, spec, [m.id], ptype, [label], dim_ids[0], cert, flt)
        scoped = scope_mod.current_scope()
        total = None
        if not scoped:
            tdata, _ = _fetch_period(ctx, spec, [m.id], ptype, [label], None, cert)
            total = _value(spec, m.id, tdata[label][TOTAL]) if TOTAL in tdata.get(label, {}) else None
        for val, parts in data.get(label, {}).items():
            rows.append({"values": {dim_ids[0]: val}, "value": _value(spec, m.id, parts)})
        exact_share = m.additivity == "additive" and total
        notes.append("Breakdown rows are never summed to a total: the total is the '(All)' row" + (
            " (additive metric: shares are of that total)." if exact_share else
            " (non-additive or ratio metric: rows overlap or are rates, so no shares are given)."))
    else:
        source = "daily mart aggregated over the period's dates"
        parts = daily_parts(spec, m)                                   # refuses non-additive with advice
        for d in dim_ids:
            resolve_dimension(spec, d, daily=True)
        flt = scope_mod.enforce_daily(spec, None)
        sql, params = build_daily_totals_query(spec, [m.id], info.start, info.end, dim_ids, flt, require_certified=cert)
        res = ctx.db.query(sql, params)
        n = len(dim_ids)
        for raw in res.rows:
            vals = {parts_p.id: raw[n + k] for k, parts_p in enumerate(parts)}
            rows.append({"values": dict(zip(dim_ids, raw[:n], strict=True)), "value": _value(spec, m.id, vals)})
        tsql, tparams = build_daily_totals_query(spec, [m.id], info.start, info.end, None, flt, require_certified=cert)
        trow = ctx.db.query(tsql, tparams).rows[0]
        total = _value(spec, m.id, {p.id: trow[k] for k, p in enumerate(parts)})
        exact_share = m.additivity == "additive" and bool(total)
        if res.truncated:
            truncated = True
            notes.append(f"Result truncated at {ctx.settings.max_rows} rows (the rows kept are not the top ones, and the "
                         "ranking below is only over them): use fewer dimensions or filter via query_daily.")
        notes.append("Combination of dimensions comes from the daily mart (additive metrics and ratios of additive parts; "
                     "ratios recomputed from summed parts, never averaged). Never add rows of a ratio.")
    rows.sort(key=lambda r: (-(r["value"] if r["value"] is not None else float("-inf")), str(r["values"])))
    for r in rows:
        if exact_share and r["value"] is not None:
            r["share_pct"] = _rounded(r["value"] / total * 100, 2)
        r["value"] = _rounded(r["value"], 8)
        r.update(_percent_extra(spec, m, r["value"]))
    if len(rows) > MAX_ROWS:
        truncated = True
        notes.append(f"Only the top {MAX_ROWS} rows are returned.")
    rows = rows[:MAX_ROWS]
    return {"domain": spec.domain, "metric": m.id, "period": {"period_type": ptype, "period": label,
            "period_start": jsonable(info.start), "period_end": jsonable(info.end), "is_partial": info.partial},
            "dims": dim_ids, "source": source, "total": _rounded(total, 8) if total is not None else None,
            "data": rows, "row_count": len(rows), "truncated": truncated, "data_through": ctx.data_through(spec),
            "metrics": _status(ctx, spec, [m.id]), "notes": notes}


# ------------------------------------------------------------------------------------------ get_trend
def _bucket_label(grain: str, d: dt.date) -> str:
    if grain == "day":
        return d.isoformat()
    if grain == "week":
        y, w, _ = d.isocalendar()
        return f"{y}-W{w:02d}"
    return f"{d.year}-{d.month:02d}"


def _bucket_end(grain: str, d: dt.date) -> dt.date:
    if grain == "day":
        return d
    if grain == "week":
        return d + dt.timedelta(days=6)
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


@_guard
def get_trend(metric: str, grain: str, start: str, end: str, dim: str | None = None, domain: str = DEFAULT_DOMAIN,
              *, require_certified: bool | None = None, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    require_daily(spec, "get_trend")
    m = resolve_metrics(spec, metric, require_certified=cert)[0]
    g = str(grain).strip().lower()
    if g not in ("day", "week", "month"):
        raise QueryError(f"Unknown grain {grain!r}. Valid: ['day', 'week', 'month'].")
    d0, d1 = _parse_date(start, "start"), _parse_date(end, "end")
    if d0 > d1:
        raise QueryError(f"start {d0} is after end {d1}.")
    dim_ids = _dims_list(spec, [dim] if dim else [], limit=1)
    dim_id = dim_ids[0] if dim_ids else None
    notes = caveats(ctx, spec, [m.id], dim_ids)
    try:
        parts = daily_parts(spec, m)
        daily_ok = not (dim_id and not spec.dimensions[dim_id].in_daily_mart)
        daily_reason = f"dimension {dim_id!r} is not in the daily mart" if not daily_ok else ""
    except QueryError as exc:
        parts, daily_ok, daily_reason = [], False, str(exc)
    points: list[dict[str, Any]] = []
    if daily_ok:
        source = "daily mart (additive: summed per bucket; ratios recomputed from summed parts)"
        flt = scope_mod.enforce_daily(spec, None)
        sql, params = build_daily_query(spec, [p.id for p in parts], d0, d1, g, [dim_id] if dim_id else None, flt,
                                        require_certified=cert)
        res = ctx.db.query(sql, params, max_rows=MAX_ROWS)
        if res.truncated:
            raise QueryError(f"The range gives more than {MAX_ROWS} rows at grain {g!r}: use a coarser grain or a "
                             "shorter range.")
        off = 1 + (1 if dim_id else 0)
        for raw in res.rows:
            bucket: dt.date = raw[0]
            vals = {p.id: raw[off + k] for k, p in enumerate(parts)}
            edge = bucket < d0 or _bucket_end(g, bucket) > d1
            points.append({"period": _bucket_label(g, bucket), "period_start": bucket.isoformat(),
                           "group": raw[1] if dim_id else TOTAL, "value": _value(spec, m.id, vals),
                           "partial_bucket": bool(edge) and g != "day"})
        if g != "day":
            notes.append(f"Buckets are {'ISO weeks (Monday start)' if g == 'week' else 'calendar months'}; buckets "
                         "flagged partial_bucket hold only days inside the requested range.")
    else:
        if g == "day":
            raise QueryError(f"Metric {m.id!r} has no daily series: {daily_reason.rstrip('.')}. Use grain='week' or 'month' "
                             "(read from the period mart, exact for distinct counts).")
        if not m.in_period_mart:
            raise QueryError(f"Metric {m.id!r} is not available in the period mart either: {daily_reason}.")
        source = f"period mart, period_type={g} (stored per period, exact for distinct counts and ratios)"
        notes.append(f"Read from the period mart because: {daily_reason.rstrip('.')}.")
        sql = (f"SELECT period_label FROM {_table(spec.tables['periods'])} WHERE period_type = ? AND period_end >= ? "
               "AND period_start <= ? ORDER BY period_sort")
        labels = [r[0] for r in ctx.db.query(sql, [g, d0, d1], max_rows=200).rows]
        if not labels:
            raise QueryError(f"No {g} periods between {d0} and {d1}. Call list_periods(period_type={g!r}).")
        _bd, flt = scope_mod.enforce_period(spec, dim_id, None)
        data, meta = _fetch_period(ctx, spec, [m.id], g, labels, dim_id, cert, flt)
        for lab in labels:
            for val, prts in data.get(lab, {}).items():
                points.append({"period": lab, "period_start": jsonable(meta[lab]["period_start"]),
                               "group": val, "value": _value(spec, m.id, prts), "partial_bucket": meta[lab]["is_partial"]})
        if any(p["partial_bucket"] for p in points):
            notes.append("Some periods are partial (BR06): do not compare them with complete periods without saying so.")
    groups = list(dict.fromkeys(p["group"] for p in points))
    summary = {}
    for grp in groups:
        s = R.series_summary([(p["period"], p["value"]) for p in points if p["group"] == grp])
        summary[grp] = s
    for p in points:
        p["value"] = _rounded(p["value"], 8)
        p.update(_percent_extra(spec, m, p["value"]))
    notes.append("Series are aggregates; the largest change is the biggest absolute move between two consecutive periods.")
    return {"domain": spec.domain, "metric": m.id, "grain": g, "range": {"start": d0.isoformat(), "end": d1.isoformat()},
            "dimension": dim_id, "source": source, "series": points, "summary": summary, "row_count": len(points),
            "truncated": False, "data_through": ctx.data_through(spec), "metrics": _status(ctx, spec, [m.id]),
            "notes": notes}


# ------------------------------------------------------------------------------------------ compare_periods
def _ratio_rows(spec: Spec, m, dim_id: str, data: dict, l1: str, l2: str, values: list[str], t1: float | None,
                t2: float | None, additive: bool, rows: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Per-segment rows of a RATIO metric. Segment ratios do not add up, so contributions are never `abs_change / total`:
    when numerator and denominator are additive across the dimension the change is split by mix vs rate (rca.mix_rate:
    rate + mix per segment add up to the change of the ratio); otherwise rows only show the values. A segment that has
    no denominator in a period is ABSENT there (None, entering/leaving), never a ratio of 0."""
    def seg(lab: str, v: str) -> float | None:
        return _value(spec, m.id, data[lab][v]) if v in data.get(lab, {}) else None

    if not additive:
        for v in values:
            x1, x2 = seg(l1, v), seg(l2, v)
            ab, pc = _chg(x1, x2)
            rows.append({"value": v, "p1": x1, "p2": x2, "abs_change": ab, "pct_change": pc})
        return False, [(f"{m.id} is a ratio whose parts are not both additive across {dim_id}, so segment changes cannot "
                        "be split into contributions to the total change: rows are ranked by absolute change but not "
                        "summed and no contribution shares are given.")]
    num, den = m.numerator, m.denominator
    def part(lab: str, k: str) -> dict[str, Any]:
        return {v: p.get(k) for v, p in data.get(lab, {}).items()}

    try:
        mr = R.mix_rate(part(l1, num), part(l1, den), part(l2, num), part(l2, den),
                        None if t1 is None or t2 is None else t2 - t1)
    except R.RcaRefusal as exc:
        for v in values:
            x1, x2 = seg(l1, v), seg(l2, v)
            ab, pc = _chg(x1, x2)
            rows.append({"value": v, "p1": x1, "p2": x2, "abs_change": ab, "pct_change": pc})
        return False, [f"No contribution split: {exc}"]
    total_change = None if t1 is None or t2 is None else t2 - t1
    for it in mr["items"]:
        x1, x2 = it["ratio_p1"], it["ratio_p2"]
        ab, pc = _chg(x1, x2)
        status = ("entering: absent in p1" if x1 is None and x2 is not None else
                  "leaving: absent in p2" if x2 is None and x1 is not None else
                  "absent in both" if x1 is None else "present in both")
        row = {"value": it["value"], "p1": x1, "p2": x2, "abs_change": ab, "pct_change": pc, "status": status,
               "weight_p1": it["weight_p1"], "weight_p2": it["weight_p2"], "rate_effect": it["rate_effect"],
               "mix_effect": it["mix_effect"], "effect": it["effect"]}
        if total_change:
            row["contribution_pct"] = it["effect"] / total_change * 100
        rows.append(row)
    notes = [(f"Ratio metric: segment ratios do not add up, so each row's `effect` = rate effect (its own ratio moved, at "
              f"the old weight) + mix effect (its share of {den} moved); effects add up to the change of the ratio and "
              "`contribution_pct` is effect / total change. Rows are ranked by |effect|, not by the change of the segment "
              "ratio. A segment absent in a period has no ratio there (p1/p2 null): its whole effect is mix.")]
    if mr["caveat"]:
        notes.append(mr["caveat"])
    return True, notes


@_guard
def compare_periods(metric: str, period_type: str, p1: str, p2: str, dim: str | None = None,
                    domain: str = DEFAULT_DOMAIN, *, require_certified: bool | None = None,
                    ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    refuse_no_daily_periods(spec, "compare_periods")
    m = resolve_metrics(spec, metric, require_certified=cert)[0]
    ptype = _ptype(period_type, allow_ltd=False)
    l1, l2 = _norm_label(ptype, p1), _norm_label(ptype, p2)
    if l1 == l2:
        raise QueryError("p1 and p2 are the same period: pick two different periods.")
    infos = _resolve_periods(ctx, spec, ptype, [l1, l2])
    dim_ids = _dims_list(spec, [dim] if dim else [], limit=1)
    dim_id = dim_ids[0] if dim_ids else None
    notes = caveats(ctx, spec, [m.id], dim_ids) + _partial_note(list(infos.values()))
    tdata, _ = _fetch_period(ctx, spec, [m.id], ptype, [l1, l2], None, cert)
    _need_totals(tdata, [l1, l2], m.id)
    t1, t2 = _value(spec, m.id, tdata[l1][TOTAL]), _value(spec, m.id, tdata[l2][TOTAL])
    a_total, pct_total = _chg(t1, t2)
    rows: list[dict[str, Any]] = []
    ranked = False
    if dim_id:
        _bd, flt = scope_mod.enforce_period(spec, dim_id, None)
        data, _ = _fetch_period(ctx, spec, [m.id], ptype, [l1, l2], dim_id, cert, flt)
        values = list(dict.fromkeys([*data.get(l1, {}), *data.get(l2, {})]))
        ranked = additive_across(spec, m, dim_id)
        if m.is_ratio:
            ranked, extra = _ratio_rows(spec, m, dim_id, data, l1, l2, values, t1, t2, ranked, rows)
            notes += extra
        else:
            for v in values:
                x1 = _value(spec, m.id, data[l1][v]) if v in data.get(l1, {}) else None
                x2 = _value(spec, m.id, data[l2][v]) if v in data.get(l2, {}) else None
                if ranked:                                     # additive: a missing value is a true zero
                    x1, x2 = x1 or 0.0, x2 or 0.0
                ab, pc = _chg(x1, x2)
                row = {"value": v, "p1": x1, "p2": x2, "abs_change": ab, "pct_change": pc}
                if ranked and a_total:
                    row["contribution_pct"] = ab / a_total * 100
                rows.append(row)
            notes.append("Rows ranked by absolute change; for additive metrics `contribution_pct` is the row's share of "
                         "the total change (the shares add up to 100%)." if ranked else
                         "Rows ranked by absolute change; this metric is not additive across the dimension (overlap or a "
                         "rate), so no contribution shares are given and rows are not summed.")
        rows.sort(key=lambda r: (-(abs(r.get("effect", r["abs_change"])) if r.get("effect", r["abs_change"]) is not None
                                   else -1.0), str(r["value"])))
    else:
        rows.append({"value": TOTAL, "p1": t1, "p2": t2, "abs_change": a_total, "pct_change": pct_total})
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
        for k in ("p1", "p2", "abs_change"):
            r[k] = _rounded(r[k], 8)
        r["pct_change"] = _rounded(r["pct_change"], 2)
        if "contribution_pct" in r:
            r["contribution_pct"] = _rounded(r["contribution_pct"], 2)
        for k in ("rate_effect", "mix_effect", "effect"):
            if k in r:
                r[k] = _rounded(r[k], 8)
    if m.percent:
        notes.append("Percent metric: p1/p2/abs_change are fractions (abs_change x 100 = percentage points).")
    return {"domain": spec.domain, "metric": m.id, "period_type": ptype,
            "p1": {"period": l1, "period_start": jsonable(infos[l1].start), "period_end": jsonable(infos[l1].end)},
            "p2": {"period": l2, "period_start": jsonable(infos[l2].start), "period_end": jsonable(infos[l2].end)},
            "dimension": dim_id, "total": {"p1": _rounded(t1, 8), "p2": _rounded(t2, 8), "abs_change": _rounded(a_total, 8),
                                           "pct_change": _rounded(pct_total, 2)},
            "ranked_by_contribution": bool(ranked), "data": rows, "row_count": len(rows), "truncated": False,
            "data_through": ctx.data_through(spec), "metrics": _status(ctx, spec, [m.id]), "notes": notes}


# ------------------------------------------------------------------------------------------ question trees
def _tree_problems(ctx: Context, tree: QuestionTree) -> list[str]:
    metric_ids, dim_ids = ctx.registry.all_metric_ids(), ctx.registry.all_dimension_ids()
    out = []
    for mid in [tree.root_metric, *tree.decompose]:
        if mid not in metric_ids:
            out.append(f"unknown metric {mid!r}")
    for b in tree.branches:
        if not isinstance(b, dict) or b.get("by") not in dim_ids:
            out.append(f"branch dimension {b.get('by') if isinstance(b, dict) else b!r} is unknown")
    return out


@_guard
def get_question_tree(id: str, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    tree = ctx.registry.trees.get(str(id).strip())
    if tree is None:
        raise FdpError(f"Unknown question tree {id!r}. Available trees: {sorted(ctx.registry.trees)}.")
    problems = _tree_problems(ctx, tree)
    if problems:
        raise FdpError(f"Question tree {tree.id!r} is invalid: {'; '.join(problems)}. Ask the semantic steward to fix it.")
    return {"id": tree.id, "question": tree.question, "root_metric": tree.root_metric, "decompose": tree.decompose,
            "branches": tree.branches, "stop_when": tree.stop_when, "valid": True,
            "used_by": "analyze_rca follows these branches in order (stop: one value explains >= 80% or depth 3)",
            "notes": ["Descriptive only, not causal."]}


def pick_tree(trees: dict[str, QuestionTree], spec: Spec, m, tree_id: str | None) -> QuestionTree | None:
    """Domain-aware tree choice: an explicit `tree_id` (validated) wins; otherwise the first tree whose root_metric is the
    metric AND whose every branch dimension exists in THIS domain; otherwise None (the caller falls back to the domain's own
    dimensions). A tree written for another domain's dimensions (e.g. sales_channel) is never used here."""
    if tree_id:
        t = trees.get(str(tree_id).strip())
        if t is None:
            raise QueryError(f"Unknown question tree {tree_id!r}. Available trees: {sorted(trees)}.")
        if t.root_metric != m.id:
            raise QueryError(f"Question tree {t.id!r} is about {t.root_metric!r}, not {m.id!r}. Trees for {m.id!r}: "
                             f"{[x.id for x in trees.values() if x.root_metric == m.id]}.")
        return t
    return next((t for t in trees.values() if t.root_metric == m.id and t.branches
                 and all(isinstance(b, dict) and b.get("by") in spec.dimensions for b in t.branches)), None)


def _pick_tree(ctx: Context, spec: Spec, m, tree_id: str | None) -> QuestionTree | None:
    return pick_tree(ctx.registry.trees, spec, m, tree_id)


# ------------------------------------------------------------------------------------------ analyze_rca
def _branch(spec: Spec, m, dim_id: str, d1: dict, d2: dict, tot1: dict, tot2: dict) -> dict[str, Any] | None:
    """One dimension's split. Returns None when the metric cannot be split this way (caller records why)."""
    if m.is_ratio:
        num, den = m.numerator, m.denominator
        r1, r2 = _value(spec, m.id, tot1), _value(spec, m.id, tot2)
        mr = R.mix_rate({v: p.get(num) for v, p in d1.items()}, {v: p.get(den) for v, p in d1.items()},
                        {v: p.get(num) for v, p in d2.items()}, {v: p.get(den) for v, p in d2.items()},
                        None if r1 is None or r2 is None else r2 - r1)
        return {"dimension": dim_id, "kind": "mix_vs_rate", "exact": True, "top_drivers": R.mix_rate_view(mr["items"]),
                "explains_pct": _rounded(mr["explains_top1_pct"], 2), "explains_top3_pct": _rounded(mr["explains_top3_pct"], 2),
                "delta_ratio": _rounded(mr["delta_ratio"], 8), "rate_effect_total": _rounded(mr["rate_effect_total"], 8),
                "mix_effect_total": _rounded(mr["mix_effect_total"], 8), "residual": _rounded(mr["residual"], 12),
                "untied_residual": _rounded(mr["untied_residual"], 12), "caveat": mr["caveat"],
                "sum_contributions": _rounded(sum(i["contribution"] for i in mr["items"]) if mr["delta_ratio"] else None, 8)}
    exact = additive_across(spec, m, dim_id)
    att = R.additive_attribution({v: p.get(m.id) for v, p in d1.items()}, {v: p.get(m.id) for v, p in d2.items()},
                                 tot1.get(m.id), tot2.get(m.id))
    out = {"dimension": dim_id, "kind": "contribution", "exact": exact, "top_drivers": R.drivers_view(att["items"]),
           "explains_pct": _rounded(att["explains_top1_pct"], 2), "explains_top3_pct": _rounded(att["explains_top3_pct"], 2),
           "sum_contributions": _rounded(att["sum_contributions"], 8), "residual": _rounded(att["residual"], 8)}
    if not exact:
        out["note"] = (f"{m.id} is not additive across {dim_id}: values overlap, so contributions do not add up to 1 "
                       "(the residual is the overlap). Read each value's change on its own.")
    return out


def _kpi_split(ctx: Context, spec: Spec, m, tree: QuestionTree, ptype: str, l1: str, l2: str, v1: float | None,
               v2: float | None, cert: bool) -> dict[str, Any]:
    names = list(tree.decompose)
    try:
        drivers = resolve_metrics(spec, names, require_certified=cert)
    except QueryError as exc:
        return {"applicable": False, "reason": str(exc)}
    off = [d.id for d in drivers if not d.in_period_mart]
    if off:
        return {"applicable": False, "reason": f"drivers {off} are not in the period mart, so they cannot be read at '(All)'."}
    data, _ = _fetch_period(ctx, spec, names, ptype, [l1, l2], None, cert)
    x1 = {n: _value(spec, n, data.get(l1, {}).get(TOTAL, {})) for n in names}
    x2 = {n: _value(spec, n, data.get(l2, {}).get(TOTAL, {})) for n in names}
    for lab, x, target in ((l1, x1, v1), (l2, x2, v2)):
        if any(v is None for v in x.values()) or target is None:
            return {"applicable": False, "reason": f"a driver is missing or undefined (zero denominator) in {lab}: the log-mean split is not possible."}
        if not R.product_identity_holds(x, target):
            return {"applicable": False, "reason": (
                f"the drivers {names} do not multiply to {m.id} in {lab}, so a multiplicative (log-mean) split is not "
                "valid for this tree; use the segment branches (additive contributions, mix vs rate) instead.")}
    try:
        res = R.lmdi(x1, x2)
    except R.RcaRefusal as exc:
        return {"applicable": False, "reason": str(exc)}
    return {"applicable": True, "method": res["method"], "identity": f"{m.id} = " + " x ".join(names),
            "change": _rounded(res["change"], 8), "sum_contributions": _rounded(res["sum_contributions"], 8),
            "residual": _rounded(res["residual"], 12),
            "drivers": [{"driver": d["driver"], "p1": _rounded(d["p1"], 8), "p2": _rounded(d["p2"], 8),
                         "pct_change": _rounded(d["pct_change"], 2), "contribution": _rounded(d["contribution"], 8),
                         "explains_pct": _rounded(d["share"] * 100, 2) if d["share"] is not None else None}
                        for d in res["drivers"]]}


def _drill(ctx: Context, spec: Spec, m, tree: QuestionTree, info1: PeriodInfo, info2: PeriodInfo, total_change: float,
           cert: bool) -> dict[str, Any]:
    usable, skipped = [], []
    for b in tree.branches:
        d = resolve_dimension(spec, b["by"])
        (usable if d.in_daily_mart else skipped).append(d.id)
    if not usable:
        return {"levels": [], "stopped_because": f"no branch dimension of {tree.id!r} is in the daily mart", "skipped": skipped}

    def fetch(filters, dim_id):
        out = []
        for info in (info1, info2):
            sql, params = build_daily_totals_query(spec, [m.id], info.start, info.end, [dim_id], filters, require_certified=cert)
            out.append({row[0]: row[1] for row in ctx.db.query(sql, params).rows})
        return out[0], out[1]

    res = R.drill_down(fetch, usable, total_change)
    if skipped:
        res["skipped"] = [f"{s}: not in the daily mart" for s in skipped]
    return res


@_guard
def analyze_rca(metric: str, period_type: str, p1: str, p2: str, tree: str | None = None, dims: list[str] | None = None,
                domain: str = DEFAULT_DOMAIN, *, require_certified: bool | None = None,
                ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    if scope_mod.current_scope():
        raise scope_mod.ScopeError("Access denied: analyze_rca reads totals and several dimensions at once, which a data "
                                   "scope (FDP_SCOPE) does not allow. Use query_daily with the scope's filters.")
    refuse_no_daily_periods(spec, "analyze_rca")
    m = resolve_metrics(spec, metric, require_certified=cert)[0]
    ptype = _ptype(period_type, allow_ltd=False)
    l1, l2 = _norm_label(ptype, p1), _norm_label(ptype, p2)
    if l1 == l2:
        raise QueryError("p1 and p2 are the same period: pick two different periods.")
    infos = _resolve_periods(ctx, spec, ptype, [l1, l2])
    qt = _pick_tree(ctx, spec, m, tree)
    if dims:
        dim_ids = _dims_list(spec, dims, limit=8)
    elif qt and qt.branches:
        dim_ids = list(dict.fromkeys(resolve_dimension(spec, b["by"]).id for b in qt.branches))
    else:
        dim_ids = spec.daily_dimensions()
    if not dim_ids:
        raise QueryError(f"no RCA dimensions available for {spec.domain}.{m.id}: neither a question tree nor the domain's "
                         "daily mart offers a dimension to split by.")
    if not m.in_period_mart:
        raise QueryError(f"Metric {m.id!r} is only in the daily mart: use get_trend / query_daily.")

    tdata, _ = _fetch_period(ctx, spec, [m.id], ptype, [l1, l2], None, cert)
    _need_totals(tdata, [l1, l2], m.id)
    tot1, tot2 = tdata[l1][TOTAL], tdata[l2][TOTAL]
    v1, v2 = _value(spec, m.id, tot1), _value(spec, m.id, tot2)
    if v1 is None or v2 is None:
        raise QueryError(f"{m.id} is undefined in one of the periods (zero denominator).")
    change = v2 - v1
    total_change = {"p1": _rounded(v1, 8), "p2": _rounded(v2, 8), "abs": _rounded(change, 8),
                    "pct": _rounded(R.pct(change, v1), 2)}
    if m.percent:
        total_change["change_points"] = _rounded(change * 100, 2)

    branches, skipped = [], []
    for dim_id in dim_ids:
        if m.is_ratio and not additive_across(spec, m, dim_id):
            bad = [p for p in (m.numerator, m.denominator) if not additive_across(spec, spec.metrics[p], dim_id)]
            skipped.append({"dimension": dim_id, "reason": f"{bad} is not additive across {dim_id}, so a mix-vs-rate "
                            "split would be wrong; skipped"})
            continue
        data, _ = _fetch_period(ctx, spec, [m.id], ptype, [l1, l2], dim_id, cert)
        d1, d2 = data.get(l1, {}), data.get(l2, {})
        if not d1 and not d2:
            skipped.append({"dimension": dim_id, "reason": "no rows for these periods"})
            continue
        try:
            b = _branch(spec, m, dim_id, d1, d2, tot1, tot2)
        except R.RcaRefusal as exc:
            skipped.append({"dimension": dim_id, "reason": str(exc)})
            continue
        if b:
            branches.append(b)

    kpi = None
    if qt and qt.decompose:
        kpi = _kpi_split(ctx, spec, m, qt, ptype, l1, l2, v1, v2, cert)

    drill = None
    if m.additivity == "additive" and m.in_daily_mart and not m.is_ratio and qt and qt.branches and change != 0:
        drill = _drill(ctx, spec, m, qt, infos[l1], infos[l2], change, cert)
        stopped = drill["stopped_because"]
    elif qt is None:
        stopped = "no question tree for this metric: only the flat segment branches were computed"
    elif change == 0:
        stopped = "the total change is zero: nothing to attribute"
    else:
        stopped = ("drill-down follows the tree through the daily mart and needs an additive metric with a daily "
                   f"column; {m.id!r} is {m.additivity} (see the mix-vs-rate or segment branches instead)")

    used_dims = list(dict.fromkeys([*[b["dimension"] for b in branches],
                                    *([lv["dimension"] for lv in drill["levels"]] if drill else [])]))
    cav = caveats(ctx, spec, [m.id, *(qt.decompose if qt and kpi and kpi.get("applicable") else [])], used_dims)
    cav += _partial_note(list(infos.values()))
    cav += [f"{b['dimension']}: {b['caveat']}" for b in branches if b.get("caveat")]
    cav.append("Descriptive attribution, not causal: it says which segments moved, not why.")
    if m.is_ratio:
        cav.append("Ratio split: rate effect = the segment's own ratio moved; mix effect = its weight moved; the two add "
                   "up exactly to the change of the ratio.")
    out = {"domain": spec.domain, "metric": m.id, "period_type": ptype,
           "p1": {"period": l1, "period_start": jsonable(infos[l1].start), "period_end": jsonable(infos[l1].end)},
           "p2": {"period": l2, "period_start": jsonable(infos[l2].start), "period_end": jsonable(infos[l2].end)},
           "total_change": total_change, "tree": qt.id if qt else None, "branches": branches}
    if skipped:
        out["skipped_dimensions"] = skipped
    if kpi is not None:
        out["kpi_split"] = kpi
    if drill is not None:
        out["drilldown"] = drill["levels"]
        if drill.get("skipped"):
            out["drilldown_skipped"] = drill["skipped"]
    out.update({"stopped_because": stopped, "caveats": cav, "data_through": ctx.data_through(spec),
                "metrics": _status(ctx, spec, [m.id]), "notes": []})
    return out
