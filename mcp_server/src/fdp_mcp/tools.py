"""Tool implementations (plain functions returning JSON-able dicts). server.py registers them with MCP.

Shape of every tool: validate against the semantic spec -> pure builder -> read-only DuckDB -> shape -> envelope
{domain, period/data_through, metrics (+status), data, row_count, truncated, notes}.
"""
from __future__ import annotations

import functools
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from . import alerts as alerts_mod
from . import scope as scope_mod
from .db import Database, DatabaseError
from .definitions import DefinitionError, Manifest, column_summary
from .env import Settings, load_settings
from .registry import TOTAL, Registry, Rule, Spec, SpecError, load_registry
from .sql_builders import (
    QueryError,
    _table,
    build_daily_query,
    build_period_query,
    check_period_type,
    jsonable,
    require_daily,
    resolve_dimension,
    resolve_metrics,
    shape_daily_rows,
    shape_period_rows,
)

DEFAULT_DOMAIN = "sales"
# An unconfirmed (assumed) rule is surfaced automatically when a result touches these columns / dimensions.
# Rules not listed here fall back to "the metric id is in the rule's used_by".
UNCONFIRMED_TRIGGERS: dict[str, set[str]] = {"BR05": {"sales_channel"}}


CERT_NOTE = ["Only certified metrics are served (FDP_REQUIRE_CERTIFIED=true); draft ones are refused."]


class FdpError(ToolError):
    """Explicit, actionable tool error (unknown metric/dimension, refusal, missing data)."""


def _guard(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (QueryError, scope_mod.ScopeError, DatabaseError, SpecError, DefinitionError) as exc:
            raise FdpError(str(exc)) from exc
    return wrapper


# ------------------------------------------------------------------------------------------ context
@dataclass
class Context:
    settings: Settings
    registry: Registry
    db: Database
    manifest: Manifest | None = None
    _through: dict[str, str] = field(default_factory=dict)

    def spec(self, domain: str | None) -> Spec:
        return self.registry.spec(domain or DEFAULT_DOMAIN)

    def certified_only(self, override: bool | None) -> bool:
        return self.settings.require_certified if override is None else override

    def data_through(self, spec: Spec) -> str | None:
        if spec.domain not in self._through:
            row = self.db.query(f"SELECT max(data_through) FROM {_table(spec.tables['periods'])}", max_rows=1).rows
            self._through[spec.domain] = jsonable(row[0][0]) if row and row[0][0] else None
        return self._through[spec.domain]


def build_context(settings: Settings | None = None) -> Context:
    s = settings or load_settings()
    manifest = Manifest.load(s.manifest_path) if s.manifest_path.is_file() else None
    problems: list[str] = []
    registry = load_registry(s.semantic_dir, problems)        # an unreadable question tree must not stop serving
    for p in problems:
        print(f"fdp_mcp warning: {p}", file=sys.stderr)
    return Context(s, registry, Database(s.duckdb_path, s.max_rows, s.query_timeout_s), manifest)


_CTX: Context | None = None


def get_context() -> Context:
    global _CTX
    if _CTX is None:
        _CTX = build_context()
    return _CTX


def set_context(ctx: Context | None) -> None:
    global _CTX
    _CTX = ctx


# ------------------------------------------------------------------------------------------ shared pieces
def _metric_info(spec: Spec, ids: list[str]) -> list[dict[str, Any]]:
    out = []
    for i in ids:
        m = spec.metrics[i]
        info = {"id": m.id, "label": m.label, "unit": m.unit, "additivity": m.additivity, "status": m.status}
        if m.is_ratio:
            info["formula"] = m.formula
            info["percent"] = m.percent
        out.append(info)
    return out


def _components(spec: Spec, ids: list[str]) -> set[str]:
    out: set[str] = set()
    for i in ids:
        m = spec.metrics[i]
        out |= {m.numerator, m.denominator} if m.is_ratio else {m.id}
    return {c for c in out if c}


def caveats(ctx: Context, spec: Spec, metric_ids: list[str], dim_ids: list[str]) -> list[str]:
    """Notes every result must carry: price index, draft metrics, and assumed (unconfirmed) business rules."""
    notes = []
    parts = _components(spec, metric_ids) | set(metric_ids)
    if any("price index" in spec.metrics[m].unit for m in parts):
        notes.append("Money values are a price index (BR01), not currency; sales are gross, net sales is not available.")
    draft = [m for m in metric_ids if spec.metrics[m].status != "certified"]
    if draft:
        notes.append(f"Metrics {draft} are not certified yet (status draft): present them as draft numbers.")
    deps = {d.split(".")[-1] for m in parts for d in spec.metrics[m].depends_on}
    for rule in ctx.registry.rules.values():
        if rule.confirmed is not False:
            continue
        cols = UNCONFIRMED_TRIGGERS.get(rule.id)
        touched = bool(cols and (cols & deps or cols & set(dim_ids))) if cols else bool(set(rule.used_by) & set(metric_ids))
        if touched:
            notes.append(f"CAVEAT {rule.id} ({rule.name}) is ASSUMED, not confirmed: {rule.rule} "
                         f"To confirm: {rule.confirm_with or 'n/a'}. State this caveat in the answer.")
    return notes


def _envelope(ctx: Context, spec: Spec, metric_ids: list[str], data: list[dict], truncated: bool,
              notes: list[str], **extra: Any) -> dict[str, Any]:
    if truncated:
        notes.append(f"Result truncated at {ctx.settings.max_rows} rows: narrow the periods, dates or dimensions.")
    return {"domain": spec.domain, **extra, "data_through": ctx.data_through(spec),
            "metrics": _metric_info(spec, metric_ids), "data": data, "row_count": len(data), "truncated": truncated,
            "notes": notes}


def _as_names(breakdown) -> list[str]:
    return [breakdown] if isinstance(breakdown, str) else list(breakdown or [])


def _first_dim(breakdown) -> str | None:
    dims = [breakdown] if isinstance(breakdown, str) else list(breakdown or [])
    dims = [d for d in dims if d != TOTAL]
    return dims[0] if len(dims) == 1 else None


# ------------------------------------------------------------------------------------------ catalogue tools
def _period_types(ctx: Context, spec: Spec) -> list[str]:
    """Period types of the domain: declared/standard ones, or (no-daily domain, nothing declared) those in the periods mart."""
    valid = spec.valid_period_types()
    if valid is not None:
        return valid
    try:
        return [r[0] for r in ctx.db.query(f"SELECT DISTINCT period_type FROM {_table(spec.tables['periods'])} "
                                           "ORDER BY 1", max_rows=20).rows]
    except DatabaseError:
        return []


@_guard
def list_metrics(domain: str = DEFAULT_DOMAIN, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    try:
        through = ctx.data_through(spec)
    except DatabaseError:
        through = None
    metrics = []
    for m in spec.metrics.values():
        where = [t for t, ok in (("query_metrics", m.in_period_mart),
                                 ("query_daily", m.in_daily_mart and m.additivity == "additive")) if ok]
        entry = {"id": m.id, "label": m.label, "kind": m.kind, "unit": m.unit, "additivity": m.additivity,
                 "status": m.status, "queryable_with": where, "description": m.description}
        if m.is_ratio:
            entry.update(formula=m.formula, percent=m.percent)
        metrics.append(entry)
    dims = [{"id": d.id, "label": d.label, "values": d.values, "synonyms": d.synonyms,
             "in_daily_mart": d.in_daily_mart, "description": d.description} for d in spec.dimensions.values()]
    return {"domain": spec.domain, "domains_available": sorted(ctx.registry.specs), "data_through": through,
            "period_types": _period_types(ctx, spec), "has_daily_grain": spec.has_daily, "metrics": metrics, "dimensions": dims,
            "period_notes": spec.period_notes,
            "notes": CERT_NOTE if ctx.settings.require_certified else []}


@_guard
def list_periods(domain: str = DEFAULT_DOMAIN, period_type: str = "week", *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    ptype = check_period_type(spec, period_type)
    res = ctx.db.query(f"SELECT period_label, period_start, period_end, is_partial FROM {_table(spec.tables['periods'])} "
                       "WHERE period_type = ? ORDER BY period_sort", [ptype])
    data = [{"period": r[0], "period_start": jsonable(r[1]), "period_end": jsonable(r[2]), "is_partial": bool(r[3])}
            for r in res.rows]
    notes = ["Weeks are ISO weeks starting Monday (BR06); is_partial periods are incomplete."]
    if not spec.has_daily:
        notes = [f"Periods of {spec.domain} are evaluation runs (hold-out windows, one row per run), not calendar periods."]
        if not data:
            notes.append(f"No periods of type {ptype!r}. Period types in this domain: {_period_types(ctx, spec)}.")
    return _envelope(ctx, spec, [], data, res.truncated, notes, period_type=ptype) | {"metrics": []}


# ------------------------------------------------------------------------------------------ query tools
@_guard
def query_metrics(metrics: list[str], period_type: str, periods: list[str] | None = None,
                  breakdown: str | None = None, filters: dict[str, Any] | None = None,
                  domain: str = DEFAULT_DOMAIN, *, require_certified: bool | None = None,
                  ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    keys = spec.key_dimensions()
    key_ids = {k.id for k in keys}
    if breakdown and any(resolve_dimension(spec, b).id in key_ids for b in _as_names(breakdown) if b != TOTAL):
        breakdown = [b for b in _as_names(breakdown) if b != TOTAL and resolve_dimension(spec, b).id not in key_ids] or None
    one = _first_dim(breakdown)
    if isinstance(breakdown, (list, tuple)) and len([b for b in breakdown if b != TOTAL]) > 1:
        bd, flt = breakdown, filters                     # the builder refuses with the query_daily advice
    else:
        bd, flt = scope_mod.enforce_period(spec, one or (None if not breakdown or breakdown == TOTAL else breakdown), filters)
    sql, params = build_period_query(spec, metrics, period_type, periods, bd, flt, require_certified=cert)
    res = ctx.db.query(sql, params)
    dim_id = resolve_dimension(spec, one).id if one else None
    data = shape_period_rows(spec, metrics, res.columns, res.rows, dim_id)
    ids = [m.id for m in resolve_metrics(spec, metrics, require_certified=cert)]
    notes = caveats(ctx, spec, ids, [dim_id] if dim_id else [])
    if dim_id:
        notes.append(f"Breakdown rows by {dim_id} must never be summed to a total: the total is the row with "
                     "breakdown '(All)' (query without breakdown). Distinct counts (active_customers, visits) differ.")
    for m in ids:                                     # a share split by the dimension it is built from is trivial
        mm = spec.metrics[m]
        if mm.is_ratio and dim_id and any(dim_id in d for d in spec.metrics[mm.numerator].depends_on):
            notes.append(f"{m} by {dim_id} is 0% or 100% by construction (numerator and the split are the same "
                         f"dimension): report it without a breakdown or split by another dimension.")
    if keys:
        names = ", ".join(k.id for k in keys)
        notes.append(f"One row per {names} (carried in `keys`): there is no total row across {names}. Never add or average "
                     "these rows; compare them with each other. Rows of a breakdown are segments of ONE model's evaluation; "
                     "never sum segments.")
    partial = sorted({r["period"] for r in data if r["is_partial"]})
    if partial:
        notes.append(f"Partial periods (BR06): {partial}. Do not compare them with complete periods without saying so.")
    if not data:
        notes.append("No rows: check the period labels with list_periods.")
    labels = sorted({r["period"] for r in data})
    return _envelope(ctx, spec, ids, data, res.truncated, notes, period={"period_type": str(period_type).lower(), "periods": labels},
                     breakdown=dim_id or TOTAL)


@_guard
def query_daily(metrics: list[str], start_date: str, end_date: str, grain: str = "day",
                group_by: list[str] | None = None, filters: dict[str, Any] | None = None,
                domain: str = DEFAULT_DOMAIN, *, require_certified: bool | None = None,
                ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    cert = ctx.certified_only(require_certified)
    require_daily(spec, "query_daily")
    flt = scope_mod.enforce_daily(spec, filters)
    sql, params = build_daily_query(spec, metrics, start_date, end_date, grain, group_by, flt, require_certified=cert)
    res = ctx.db.query(sql, params)
    groups = [resolve_dimension(spec, g, daily=True).id for g in ([group_by] if isinstance(group_by, str) else group_by or [])]
    groups = list(dict.fromkeys(groups))
    ids = [m.id for m in resolve_metrics(spec, metrics, require_certified=cert)]
    data = shape_daily_rows(spec, ids, groups, res.columns, res.rows)
    notes = caveats(ctx, spec, ids, list(dict.fromkeys([*groups, *(spec.dimensions[k].id for k in flt)])))
    g = str(grain).lower()
    if g != "day":
        notes.append(f"Buckets are {'ISO weeks (Monday start)' if g == 'week' else 'calendar months'}, keyed by "
                     "period_start; the first and last bucket hold only days inside the requested range.")
    if groups:
        notes.append(f"Sums are additive across days and across {groups} values; never add them up with the "
                     "period mart's '(All)' rows.")
    return _envelope(ctx, spec, ids, data, res.truncated, notes,
                     period={"start_date": str(start_date), "end_date": str(end_date), "grain": g}, group_by=groups,
                     filters={k: v for k, v in flt.items()})


@_guard
def get_data_status(domain: str = DEFAULT_DOMAIN, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    res = ctx.db.query(f"SELECT * FROM {_table(spec.tables['status'])} ORDER BY source")
    data = [{c: jsonable(v) for c, v in zip(res.columns, r, strict=True)} for r in res.rows]
    unconfirmed = [f"{r.id} ({r.name})" for r in ctx.registry.rules.values() if r.confirmed is False]
    notes = ["The platform clock is frozen: 'today' and 'as of' mean as_of_date, the last day in the data (BR06)."]
    if unconfirmed:
        notes.append(f"Assumed business rules awaiting confirmation: {unconfirmed}.")
    status = dict(Counter(m.status for m in spec.metrics.values()))
    return _envelope(ctx, spec, [], data, res.truncated, notes, target=ctx.settings.target,
                     metric_status_counts=status) | {"metrics": []}


# ------------------------------------------------------------------------------------------ explain / describe
def _rule_dict(r: Rule, built: set[str] | None = None) -> dict[str, Any]:
    d = {"id": r.id, "name": r.name, "rule": r.rule, "value": r.value, "why": r.why, "status": r.status,
         "used_by": r.used_by, "enforced_by": r.enforced_by}
    if r.confirmed is not None:
        d["confirmed"] = r.confirmed
        d["confirm_with"] = r.confirm_with
    if r.assumptions:
        d["assumptions"] = r.assumptions
    return d


@_guard
def explain_metric(metric: str, domain: str = DEFAULT_DOMAIN, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    spec = ctx.spec(domain)
    m = spec.metrics.get(metric)
    if m is None:
        raise FdpError(f"Unknown metric {metric!r}. Available metrics: {sorted(spec.metrics)}.")
    deps = []
    for dep in m.depends_on:
        entry: dict[str, Any] = {"column": dep}
        if ctx.manifest is not None:
            try:
                parts = dep.split(".")
                entry.update(column_summary(parts[-1], ctx.manifest.column(".".join(parts[:2]), parts[2])))
                entry.pop("column", None)
                entry["column"] = dep
            except DefinitionError as exc:
                entry["definition"] = None
                entry["error"] = str(exc)
        deps.append(entry)
    comps = [c for c in (m.numerator, m.denominator) if c]
    rule_ids = [r.id for r in ctx.registry.rules.values() if m.id in r.used_by or set(comps) & set(r.used_by)]
    rules = [_rule_dict(ctx.registry.rules[i]) | {"via": "direct" if m.id in ctx.registry.rules[i].used_by else "components"}
             for i in rule_ids]
    cav = []
    if m.status != "certified":
        cav.append(f"Status {m.status}: not certified yet; label numbers as draft.")
    cav.append({"additive": "Additive across days and across values of one dimension.",
                "non_additive": "Non-additive: never sum across periods or segments; use the '(All)' row.",
                "ratio": "Ratio: recomputed from the same row's parts; never sum or average it."}.get(m.additivity, ""))
    cav += [f"{r['id']} is assumed, not confirmed: {r['rule']}" for r in rules if r.get("confirmed") is False]
    if m.daily_only:
        cav.append("Exists only in the daily mart (query_daily).")
    elif not spec.has_daily:
        cav.append(f"{spec.domain} has no daily grain: query it with query_metrics (period = evaluation run; one row per "
                   "model, optionally split by one dimension).")
    elif not m.in_daily_mart:
        cav.append("Period mart only: not available in query_daily.")
    terms = [t.term for t in ctx.registry.terms.values() if m.id in t.metrics_using]
    trees = [t.id for t in ctx.registry.trees.values() if m.id == t.root_metric or m.id in t.decompose]
    return {"domain": spec.domain, "metric": m.id, "label": m.label, "kind": m.kind, "status": m.status,
            "unit": m.unit, "additivity": m.additivity, "formula": m.formula, "description": m.description,
            "components": comps, "percent": m.percent, "owner": m.owner, "grain": m.grain,
            "available_in": [t for t, ok in (("query_metrics", m.in_period_mart), ("query_daily", m.in_daily_mart and m.additivity == "additive")) if ok],
            "depends_on": deps, "rules": rules, "caveats": [c for c in cav if c],
            "glossary_terms": terms, "question_trees": trees,
            "data_definitions_available": ctx.manifest is not None,
            "data_through": None, "notes": [] if ctx.manifest else ["dbt manifest not found: data definitions omitted."]}


def _need_manifest(ctx: Context) -> Manifest:
    if ctx.manifest is None:
        raise FdpError("Data definitions need warehouse/dbt/target/manifest.json: run `uv run dbt parse --project-dir warehouse/dbt`.")
    return ctx.manifest


@_guard
def describe_table(table: str, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    man = _need_manifest(ctx)
    schema, name = man.resolve_table(table)
    node = man.nodes[(schema, name)]
    cols = [column_summary(c, v) for c, v in (node.get("columns") or {}).items()]
    return {"table": f"{schema}.{name}", "description": (node.get("description") or "").strip(), "columns": cols,
            "column_count": len(cols), "notes": ["Definitions from the dbt manifest; no data values returned."]}


@_guard
def describe_column(table: str, column: str, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    man = _need_manifest(ctx)
    schema, name = man.resolve_table(table)
    summary = column_summary(column, man.column(table, column))
    qualified = f"{schema}.{name}.{column}"
    metrics, dims = [], []
    for spec in ctx.registry.specs.values():
        marts = {spec.tables.get("period"): "column", spec.tables.get("daily"): "daily_column"}
        for m in spec.metrics.values():
            via = "depends_on" if qualified in m.depends_on else None
            if f"{schema}.{name}" in marts and column in (m.column, m.daily_column):
                via = "mart column"
            if via:
                metrics.append({"domain": spec.domain, "metric": m.id, "status": m.status, "via": via})
        for d in spec.dimensions.values():
            if qualified in d.depends_on or (f"{schema}.{name}" in marts and d.column == column):
                dims.append({"domain": spec.domain, "dimension": d.id})
    return {"table": f"{schema}.{name}", **summary, "used_by_metrics": metrics, "used_by_dimensions": dims,
            "notes": ["Definition from the dbt manifest; no data values are returned."]}


@_guard
def get_business_rules(topic: str | None = None, *, ctx: Context | None = None) -> dict[str, Any]:
    ctx = ctx or get_context()
    rules = list(ctx.registry.rules.values())
    notes: list[str] = []
    if topic and topic.strip():
        t = topic.strip().lower()
        hit = [r for r in rules if t == r.id.lower() or t in r.name.lower() or t in r.rule.lower()
               or t in r.why.lower() or t in {u.lower() for u in r.used_by}]
        if not hit:
            raise FdpError(f"No business rule matches {topic!r}. Rules: {[f'{r.id} {r.name}' for r in rules]}.")
        rules = hit
    notes += [f"{r.id} is assumed and not confirmed yet: {r.confirm_with}" for r in rules if r.confirmed is False]
    return {"rules": [_rule_dict(r) for r in rules], "row_count": len(rules), "notes": notes}


@_guard
def list_alerts(as_of: str | None = None, lookback_weeks: int = 8, *, require_certified: bool | None = None,
                ctx: Context | None = None) -> dict[str, Any]:
    from . import analysis

    ctx = ctx or get_context()
    cert = ctx.certified_only(require_certified)

    def rca(domain: str, metric: str, period_type: str, p1: str, p2: str) -> dict[str, Any]:
        return analysis.analyze_rca(metric, period_type, p1, p2, domain=domain, ctx=ctx, require_certified=cert)

    try:
        return alerts_mod.evaluate_alerts(ctx.db, ctx.registry.specs, ctx.settings.run_results_path, as_of=as_of,
                                          lookback_weeks=lookback_weeks, rca_fn=rca, certified_only=cert)
    except ValueError as exc:
        raise FdpError(str(exc)) from exc
