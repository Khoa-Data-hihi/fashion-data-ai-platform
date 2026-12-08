"""Pure SQL builders and row shapers (no database). Identifiers come ONLY from the validated spec and are quoted;
values travel ONLY as bound `?` parameters. Every refusal says what is available instead."""
from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from .registry import DAILY_DATE_COLUMN, IDENT_RE, TOTAL, Dimension, Metric, Spec

GRAINS = ("day", "week", "month")
MAX_PERIODS = 200
_DATE_FMT = {"day": None, "week": "week", "month": "month"}


class QueryError(ValueError):
    """The request cannot be answered as asked. The message says what to do instead."""


# ------------------------------------------------------------------------------------------ helpers
def _q(name: str) -> str:
    if not IDENT_RE.match(name):                      # defence in depth: spec is validated, but never trust
        raise QueryError(f"Unsafe identifier {name!r}.")
    return f'"{name}"'


def _table(name: str) -> str:
    return ".".join(_q(p) for p in name.split("."))


def _as_list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v]


def resolve_dimension(spec: Spec, name: str, *, daily: bool = False) -> Dimension:
    """Match a dimension by id, column, label or synonym (case-insensitive)."""
    key = str(name).strip().lower()
    for d in spec.dimensions.values():
        if key in {d.id.lower(), d.column.lower(), d.label.lower(), *[s.lower() for s in d.synonyms]}:
            if daily and not d.in_daily_mart:
                raise QueryError(
                    f"Dimension {d.id!r} is not in the daily mart. Daily dimensions: {spec.daily_dimensions()}. "
                    f"For {d.id!r} use query_metrics with breakdown={d.id!r} (period mart, one dimension at a time).")
            return d
    raise QueryError(f"Unknown dimension {name!r}. Valid dimensions: {sorted(spec.dimensions)}.")


def _canonical_value(dim: Dimension, value: str) -> str:
    if not dim.values or value == "(unknown)":
        return value
    for v in dim.values:
        if v.lower() == value.lower():
            return v
    raise QueryError(f"Unknown value {value!r} for dimension {dim.id!r}. Valid values: {dim.values} "
                     "(and '(unknown)' for unmatched rows).")


def _normalise_filters(spec: Spec, filters: Mapping[str, Any] | None, *, daily: bool) -> dict[str, tuple[Dimension, list[str]]]:
    out: dict[str, tuple[Dimension, list[str]]] = {}
    for name, raw in (filters or {}).items():
        dim = resolve_dimension(spec, name, daily=daily)
        values = [_canonical_value(dim, v) for v in _as_list(raw)]
        if not values:
            raise QueryError(f"Filter on {dim.id!r} has no values.")
        out[dim.id] = (dim, values)
    return out


def resolve_metrics(spec: Spec, ids: Sequence[str] | str, *, require_certified: bool = False) -> list[Metric]:
    ids = _as_list(ids)
    if not ids:
        raise QueryError(f"No metric given. Available metrics: {sorted(spec.metrics)}.")
    out: list[Metric] = []
    for mid in dict.fromkeys(ids):
        m = spec.metrics.get(mid)
        if m is None:
            raise QueryError(f"Unknown metric {mid!r}. Available metrics: {sorted(spec.metrics)}.")
        if m.status == "deprecated":
            raise QueryError(f"Metric {mid!r} is deprecated and not served. Available: "
                             f"{sorted(k for k, v in spec.metrics.items() if v.status != 'deprecated')}.")
        if require_certified and m.status != "certified":
            raise QueryError(f"Metric {mid!r} is {m.status}, not certified, and this server serves certified metrics "
                             "only (FDP_REQUIRE_CERTIFIED=true). Ask the metric owner to certify it after its golden "
                             "question passes. Certified metrics: "
                             f"{sorted(k for k, v in spec.metrics.items() if v.status == 'certified')}.")
        out.append(m)
    return out


def _base_ids(spec: Spec, metrics: Sequence[Metric]) -> list[str]:
    ids: list[str] = []
    for m in metrics:
        ids += [m.numerator, m.denominator] if m.is_ratio else [m.id]
    return list(dict.fromkeys(i for i in ids if i))


base_ids = _base_ids


def additive_across(spec: Spec, metric: Metric, dim_id: str) -> bool:
    """Can the metric's per-value numbers be summed across the values of `dim_id`? additive: yes; ratio: only when the
    numerator AND the denominator are; non_additive: only for dimensions listed in the optional `additive_across` key
    of the metric (e.g. visits across channel), otherwise no."""
    if metric.is_ratio:
        return all(additive_across(spec, spec.metrics[p], dim_id) for p in (metric.numerator, metric.denominator))
    if metric.additivity == "additive":
        return True
    return dim_id in metric.additive_across


def _parse_date(value: Any, what: str) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise QueryError(f"{what} must be an ISO date YYYY-MM-DD, got {value!r}.") from exc


NO_DAILY_ADVICE = ("{domain} has no daily grain: its periods are evaluation runs (hold-out windows), not calendar days. "
                   "Use query_metrics(metrics, period_type, breakdown=<dimension>, domain={domain!r}) for per-model values "
                   "and per-segment splits; list_periods shows the available runs.")


def require_daily(spec: Spec, what: str = "this tool") -> None:
    """Refuse daily-grain access to a domain without a daily mart (reco), with the alternative."""
    if not spec.has_daily:
        raise QueryError(f"{what} is not available for domain {spec.domain!r}. " + NO_DAILY_ADVICE.format(domain=spec.domain))


def check_period_type(spec: Spec, period_type: Any) -> str:
    ptype = str(period_type).strip().lower()
    valid = spec.valid_period_types()
    if valid is None:
        if not IDENT_RE.match(ptype):
            raise QueryError(f"Unknown period_type {period_type!r}. Call list_periods(domain={spec.domain!r}) to see them.")
    elif ptype not in valid:
        raise QueryError(f"Unknown period_type {period_type!r}. Valid: {valid} (domain {spec.domain!r}).")
    return ptype


# ------------------------------------------------------------------------------------------ period mart
def build_period_query(spec: Spec, metrics: Sequence[str] | str, period_type: str, periods: Sequence[str] | None = None,
                       breakdown: str | Sequence[str] | None = None, filters: Mapping[str, Any] | None = None,
                       *, require_certified: bool = False) -> tuple[str, list[Any]]:
    """Rows of the period mart: one period set x the total row or ONE dimension. Returns (sql, params)."""
    chosen = resolve_metrics(spec, metrics, require_certified=require_certified)
    for m in chosen:
        if not m.in_period_mart:
            raise QueryError(f"Metric {m.id!r} exists only in the daily mart: use query_daily (it is additive), "
                             f"or pick a period metric: {sorted(k for k, v in spec.metrics.items() if v.in_period_mart)}.")
    ptype = check_period_type(spec, period_type)
    labels = _as_list(periods)
    latest_default = False
    if ptype == "ltd" and spec.has_daily:
        labels = ["LTD"]
    elif not labels and not spec.has_daily:
        latest_default = True                     # no-daily domain (reco): no label given = the latest period
    elif not labels:
        raise QueryError(f"period_type={ptype!r} needs `periods` (labels such as '2020-W12' or '2020-03'). "
                         f"Call list_periods(period_type={ptype!r}) to see them.")
    if len(labels) > MAX_PERIODS:
        raise QueryError(f"At most {MAX_PERIODS} periods per call, got {len(labels)}.")

    keys = spec.key_dimensions()
    key_ids = {k.id for k in keys}
    dims = [d for d in _as_list(breakdown) if d != TOTAL]
    dims = [d for d in dims if resolve_dimension(spec, d).id not in key_ids]   # a key dimension is always in the rows
    if len(dims) > 1:
        raise QueryError(
            f"The period mart stores ONE dimension at a time, you asked for {dims}. Combinations are not stored "
            f"because distinct counts cannot be recombined. For additive metrics (sales, units) use query_daily "
            f"with group_by={dims} (daily dimensions: {spec.daily_dimensions()}); otherwise call query_metrics once "
            "per dimension.")
    dim = resolve_dimension(spec, dims[0]) if dims else None
    flt = _normalise_filters(spec, filters, daily=False)
    for dim_id in flt:
        if dim_id in key_ids:
            continue                                    # a filter on a key dimension (model) needs no breakdown
        if dim is None:
            raise QueryError(f"Filter on {dim_id!r} needs breakdown={dim_id!r}: the total row ('(All)') cannot be "
                             "filtered. Set breakdown to the dimension you filter.")
        if dim_id != dim.id:
            raise QueryError(f"On the period mart a filter must be on the breakdown dimension ({dim.id!r}); got "
                             f"{dim_id!r}. A combination of {dim.id!r} and {dim_id!r} is only available for additive "
                             "metrics through query_daily (group_by + filters).")

    base = [spec.metrics[i] for i in _base_ids(spec, chosen)]
    select = ["period_type", "period_label", "period_sort", "period_start", "period_end", "is_partial",
              "data_through", "breakdown"]
    select += [k.column for k in keys]
    if dim:
        select.append(dim.column)
    select += [m.column for m in base]
    params: list[Any] = [ptype]
    where = ["period_type = ?"]
    if latest_default:
        where.append(f"period_label = (SELECT period_label FROM {_table(spec.tables['periods'])} WHERE period_type = ? "
                     "ORDER BY period_sort DESC, period_label DESC LIMIT 1)")
        params.append(ptype)
    else:
        where.append(f"period_label IN ({', '.join('?' * len(labels))})")
        params += labels
    where.append("breakdown = ?")
    params.append(dim.id if dim else TOTAL)
    for dim_id, (fdim, values) in flt.items():
        if dim_id in key_ids or (dim and dim_id == dim.id):
            where.append(f"{_q(fdim.column)} IN ({', '.join('?' * len(values))})")
            params += values
    order = ["period_sort"]
    if base:
        order.append(f"{_q(base[0].column)} DESC")
    order += [_q(k.column) for k in keys]
    if dim:
        order.append(_q(dim.column))
    sql = (f"SELECT {', '.join(_q(c) for c in select)}\nFROM {_table(spec.tables['period'])}\n"
           f"WHERE {' AND '.join(where)}\nORDER BY {', '.join(order)}")
    return sql, params


def _fmt(metric: Metric, value: float | None) -> str | None:
    if value is None:
        return None
    return f"{value * 100:.1f}%" if metric.percent else f"{value:,.2f}"


def jsonable(v: Any) -> Any:
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _num(v: Any, digits: int = 4) -> Any:
    if v is None:
        return None
    return round(float(v), digits) if isinstance(v, (float, Decimal)) else v


def compute_ratio(metric: Metric, numerator: Any, denominator: Any) -> float | None:
    if numerator is None or not denominator:
        return None
    return float(numerator) / float(denominator)


def shape_period_rows(spec: Spec, metrics: Sequence[str] | str, columns: Sequence[str],
                      rows: Sequence[Sequence[Any]], breakdown: str | None = None) -> list[dict[str, Any]]:
    """Turn raw mart rows into answers. Ratios are recomputed from the SAME row's base sums, never read or averaged.
    Percent ratios stay fractions in `metrics` and also get a `display` string."""
    chosen = [spec.metrics[m] for m in _as_list(metrics)]
    dim = resolve_dimension(spec, breakdown) if breakdown and breakdown != TOTAL else None
    out = []
    for raw in rows:
        r = dict(zip(columns, raw, strict=True))
        values: dict[str, Any] = {}
        display: dict[str, str] = {}
        for m in chosen:
            if m.is_ratio:
                num, den = spec.metrics[m.numerator], spec.metrics[m.denominator]
                v = compute_ratio(m, r.get(num.column), r.get(den.column))
                values[m.id] = None if v is None else round(v, 8)
                if m.percent and v is not None:
                    display[m.id] = _fmt(m, v) or ""
            else:
                values[m.id] = _num(r.get(m.column))
        out.append({
            "period_type": r["period_type"], "period": r["period_label"], "period_start": jsonable(r["period_start"]),
            "period_end": jsonable(r["period_end"]), "is_partial": bool(r["is_partial"]),
            "data_through": jsonable(r["data_through"]), "breakdown": r["breakdown"],
            "value": r[dim.column] if dim else TOTAL,
            **({"keys": {k.id: r[k.column] for k in spec.key_dimensions()}} if spec.key_dimensions() else {}),
            "metrics": values, **({"display": display} if display else {})})
    return out


# ------------------------------------------------------------------------------------------ daily mart
def build_daily_query(spec: Spec, metrics: Sequence[str] | str, start_date: Any, end_date: Any, grain: str = "day",
                      group_by: Sequence[str] | str | None = None, filters: Mapping[str, Any] | None = None,
                      *, require_certified: bool = False) -> tuple[str, list[Any]]:
    """Additive metrics over a date range from the daily mart, bucketed by day|week|month. Returns (sql, params)."""
    require_daily(spec, "query_daily")
    chosen = resolve_metrics(spec, metrics, require_certified=require_certified)
    for m in chosen:
        if m.additivity == "non_additive":
            raise QueryError(f"Metric {m.id!r} is non_additive (distinct counts cannot be summed over days): use "
                             f"query_metrics with period_type week or month. Additive metrics: "
                             f"{sorted(k for k, v in spec.metrics.items() if v.in_daily_mart and v.additivity == 'additive')}.")
        if m.is_ratio:
            raise QueryError(f"Metric {m.id!r} is a ratio ({m.formula}). query_daily returns additive metrics only: "
                             f"query {m.numerator!r} and {m.denominator!r} here and divide, or use query_metrics for "
                             "period-level ratios.")
        if not m.in_daily_mart:
            raise QueryError(f"Metric {m.id!r} is only in the period mart (no daily column): use query_metrics. "
                             f"Daily metrics: {sorted(k for k, v in spec.metrics.items() if v.in_daily_mart)}.")
    g = str(grain).strip().lower()
    if g not in GRAINS:
        raise QueryError(f"Unknown grain {grain!r}. Valid: {list(GRAINS)}.")
    start, end = _parse_date(start_date, "start_date"), _parse_date(end_date, "end_date")
    if start > end:
        raise QueryError(f"start_date {start} is after end_date {end}.")
    groups = list(dict.fromkeys(resolve_dimension(spec, n, daily=True).id for n in _as_list(group_by)))
    flt = _normalise_filters(spec, filters, daily=True)

    bucket = _q(DAILY_DATE_COLUMN) if g == "day" else f"CAST(date_trunc('{_DATE_FMT[g]}', {_q(DAILY_DATE_COLUMN)}) AS DATE)"
    gcols = [spec.dimensions[i].column for i in groups]
    select = [f"{bucket} AS period_start", *[_q(c) for c in gcols],
              *[f"SUM({_q(m.daily_column)}) AS {_q(m.id)}" for m in chosen]]
    where = [f"{_q(DAILY_DATE_COLUMN)} BETWEEN ? AND ?"]
    params: list[Any] = [start, end]
    for dim, values in flt.values():
        where.append(f"{_q(dim.column)} IN ({', '.join('?' * len(values))})")
        params += values
    n = 1 + len(gcols)
    sql = (f"SELECT {', '.join(select)}\nFROM {_table(spec.tables['daily'])}\nWHERE {' AND '.join(where)}\n"
           f"GROUP BY {', '.join(str(i) for i in range(1, n + 1))}\nORDER BY {', '.join(str(i) for i in range(1, n + 1))}")
    return sql, params


def shape_daily_rows(spec: Spec, metrics: Sequence[str] | str, group_by: Sequence[str] | None,
                     columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    chosen = _as_list(metrics)
    gids = [resolve_dimension(spec, g, daily=True) for g in _as_list(group_by)]
    out = []
    for raw in rows:
        r = dict(zip(columns, raw, strict=True))
        row: dict[str, Any] = {"period_start": jsonable(r["period_start"])}
        for d in gids:
            row[d.id] = r[d.column]
        row["metrics"] = {m: _num(r[m]) for m in chosen}
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------ daily mart, whole range
def daily_parts(spec: Spec, metric: Metric) -> list[Metric]:
    """Base metrics to sum in the daily mart for `metric` (itself, or numerator and denominator of a ratio). Refuses with
    advice when they are not additive daily columns."""
    parts = [spec.metrics[metric.numerator], spec.metrics[metric.denominator]] if metric.is_ratio else [metric]
    for p in parts:
        if p.additivity != "additive":
            what = f"its part {p.id!r} is" if metric.is_ratio else "it is"
            raise QueryError(f"Metric {metric.id!r} cannot be built from the daily mart: {what} {p.additivity} (distinct "
                             "counts cannot be summed over days or across dimensions). Use ONE dimension (the period "
                             "mart stores the exact value per value) or no dimension.")
        if not p.in_daily_mart:
            raise QueryError(f"Metric {metric.id!r} cannot be built from the daily mart: {p.id!r} has no daily column. "
                             f"Use one dimension (period mart). Daily metrics: "
                             f"{sorted(k for k, v in spec.metrics.items() if v.in_daily_mart)}.")
    return parts


def build_daily_totals_query(spec: Spec, metrics: Sequence[str] | str, start_date: Any, end_date: Any,
                             group_by: Sequence[str] | str | None = None, filters: Mapping[str, Any] | None = None,
                             *, require_certified: bool = False) -> tuple[str, list[Any]]:
    """Additive metrics (and ratios of additive metrics) summed over the WHOLE date range, optionally grouped by
    daily dimensions. One row per group; ratios are recomputed by the caller from the summed parts."""
    require_daily(spec, "The daily mart")
    chosen = resolve_metrics(spec, metrics, require_certified=require_certified)
    parts: list[Metric] = []
    for m in chosen:
        parts += daily_parts(spec, m)
    parts = list({p.id: p for p in parts}.values())
    start, end = _parse_date(start_date, "start_date"), _parse_date(end_date, "end_date")
    if start > end:
        raise QueryError(f"start_date {start} is after end_date {end}.")
    groups = list(dict.fromkeys(resolve_dimension(spec, n, daily=True).id for n in _as_list(group_by)))
    flt = _normalise_filters(spec, filters, daily=True)
    gcols = [spec.dimensions[i].column for i in groups]
    select = [*[_q(c) for c in gcols], *[f"SUM({_q(p.daily_column)}) AS {_q(p.id)}" for p in parts]]
    where = [f"{_q(DAILY_DATE_COLUMN)} BETWEEN ? AND ?"]
    params: list[Any] = [start, end]
    for dim, values in flt.values():
        where.append(f"{_q(dim.column)} IN ({', '.join('?' * len(values))})")
        params += values
    sql = (f"SELECT {', '.join(select)}\nFROM {_table(spec.tables['daily'])}\nWHERE {' AND '.join(where)}")
    if gcols:
        sql += f"\nGROUP BY {', '.join(str(i) for i in range(1, len(gcols) + 1))}"
        sql += f"\nORDER BY {len(gcols) + 1} DESC, 1"
    return sql, params
