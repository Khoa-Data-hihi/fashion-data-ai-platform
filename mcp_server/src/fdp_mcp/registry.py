"""Semantic registry: loads semantic/*/metrics.yml, glossary, business rules and question trees into typed objects
and validates them (static `validate_spec`, against DuckDB `validate_db`, against dbt `validate_*`)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .definitions import Manifest

KINDS = {"period_base", "period_ratio"}
ADDITIVITY = {"additive", "non_additive", "ratio"}
STATUSES = {"draft", "certified", "deprecated"}
TABLE_KEYS = ("period", "daily", "periods", "status")
# `daily` is optional: a domain without a daily grain (reco: evaluation runs, not days) declares no `tables.daily`.
REQUIRED_TABLE_KEYS = ("period", "periods", "status")
REQUIRED_METRIC_KEYS = ("kind", "label", "unit", "formula", "depends_on", "additivity", "status", "description")
CURRENCY_RE = re.compile(r"[€$£¥]")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
TABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
PERIOD_TYPES = ("ltd", "week", "month")
TOTAL = "(All)"
PERIOD_COLUMNS = ("period_type", "period_label", "period_sort", "period_start", "period_end", "is_partial",
                  "data_through", "breakdown")
DAILY_DATE_COLUMN = "date_day"
# In a domain without a daily mart, a dimension with this id is a key dimension (present on every mart row, never a total)
# unless its YAML says `always_present: false`. This is the reco `model` dimension: one row per model, no cross-model total.
KEY_DIMENSION = "model"


class SpecError(ValueError):
    """The semantic YAML is malformed (raised by the loaders; validate_spec reports softer problems)."""


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def extend(self, other: Report) -> Report:
        self.errors += other.errors
        self.warnings += other.warnings
        return self

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class Dimension:
    id: str
    column: str
    label: str = ""
    total_value: str = TOTAL
    values: list[str] = field(default_factory=list)
    synonyms: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    in_daily_mart: bool = True
    description: str = ""
    always_present: bool = False   # a "key" dimension: every mart row carries a concrete value (never a total), e.g. reco `model`


@dataclass
class Metric:
    id: str
    kind: str
    label: str = ""
    unit: str = ""
    formula: str = ""
    depends_on: list[str] = field(default_factory=list)
    additivity: str = "additive"
    status: str = "draft"
    description: str = ""
    grain: list[str] = field(default_factory=list)
    owner: str = ""
    column: str | None = None
    daily_column: str | None = None
    daily_only: bool = False
    numerator: str | None = None
    denominator: str | None = None
    percent: bool = False
    additive_across: list[str] = field(default_factory=list)   # optional: dimensions a non_additive metric may be summed across

    @property
    def is_ratio(self) -> bool:
        return self.kind == "period_ratio"

    @property
    def in_period_mart(self) -> bool:
        return self.kind == "period_ratio" or (self.column is not None and not self.daily_only)

    @property
    def in_daily_mart(self) -> bool:
        return self.daily_column is not None


@dataclass
class Spec:
    domain: str
    tables: dict[str, str]
    dimensions: dict[str, Dimension]
    metrics: dict[str, Metric]
    period_notes: str = ""
    period_types: list[str] | None = None      # optional YAML key; None = the standard ltd/week/month (or unchecked, no daily grain)

    @property
    def has_daily(self) -> bool:
        """False for a domain without a daily mart (reco): daily/trend/RCA tools refuse it."""
        return bool(self.tables.get("daily"))

    def daily_dimensions(self) -> list[str]:
        return [d.id for d in self.dimensions.values() if d.in_daily_mart] if self.has_daily else []

    def key_dimensions(self) -> list[Dimension]:
        """Dimensions present on every mart row (see Dimension.always_present)."""
        return [d for d in self.dimensions.values() if d.always_present]

    def valid_period_types(self) -> list[str] | None:
        """Period types the domain serves; None = not declared (and no daily grain): the database decides."""
        if self.period_types:
            return list(self.period_types)
        return list(PERIOD_TYPES) if self.has_daily else None


@dataclass
class Rule:
    id: str
    name: str
    rule: str
    value: dict[str, Any]
    why: str = ""
    used_by: list[str] = field(default_factory=list)
    enforced_by: dict[str, Any] = field(default_factory=dict)
    status: str = "proposed"
    confirmed: bool | None = None          # None = not stated; False = assumed
    confirm_with: str = ""
    assumptions: str = ""


@dataclass
class Term:
    id: str
    term: str
    definition: str
    synonyms: list[str] = field(default_factory=list)
    metrics_using: list[str] = field(default_factory=list)
    rule_refs: list[str] = field(default_factory=list)


@dataclass
class QuestionTree:
    id: str
    question: str
    root_metric: str
    decompose: list[str] = field(default_factory=list)
    branches: list[dict[str, Any]] = field(default_factory=list)
    stop_when: str = ""


@dataclass
class Registry:
    specs: dict[str, Spec]
    rules: dict[str, Rule] = field(default_factory=dict)
    terms: dict[str, Term] = field(default_factory=dict)
    trees: dict[str, QuestionTree] = field(default_factory=dict)

    def spec(self, domain: str) -> Spec:
        if domain not in self.specs:
            raise SpecError(f"Unknown domain {domain!r}. Available domains: {sorted(self.specs)}.")
        return self.specs[domain]

    def all_metric_ids(self) -> set[str]:
        return {m for s in self.specs.values() for m in s.metrics}

    def all_dimension_ids(self) -> set[str]:
        return {d for s in self.specs.values() for d in s.dimensions}


# --------------------------------------------------------------------------------------- loaders
def _as_list(v: Any) -> list:
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [v])


def spec_from_dict(raw: dict[str, Any]) -> Spec:
    if not isinstance(raw, dict) or "domain" not in raw:
        raise SpecError("metrics.yml must be a mapping with a 'domain' key.")
    dims = {}
    has_daily = bool((raw.get("tables") or {}).get("daily"))
    for did, d in (raw.get("dimensions") or {}).items():
        d = d or {}
        dims[did] = Dimension(
            id=did, column=d.get("column", did), label=d.get("label", did), total_value=d.get("total_value", TOTAL),
            values=[str(v) for v in _as_list(d.get("values"))], synonyms=_as_list(d.get("synonyms")),
            depends_on=_as_list(d.get("depends_on")), in_daily_mart=bool(d.get("in_daily_mart", True)) and has_daily,
            description=d.get("description", ""),
            always_present=bool(d.get("always_present", not has_daily and did == KEY_DIMENSION)))
    metrics = {}
    for mid, m in (raw.get("metrics") or {}).items():
        m = m or {}
        metrics[mid] = Metric(
            id=mid, kind=m.get("kind", ""), label=m.get("label", ""), unit=m.get("unit", ""),
            formula=m.get("formula", ""), depends_on=_as_list(m.get("depends_on")),
            additivity=m.get("additivity", ""), status=m.get("status", ""), description=m.get("description", ""),
            grain=_as_list(m.get("grain")), owner=m.get("owner", ""), column=m.get("column"),
            daily_column=m.get("daily_column"), daily_only=bool(m.get("daily_only", False)),
            numerator=m.get("numerator"), denominator=m.get("denominator"), percent=bool(m.get("percent", False)),
            additive_across=[str(x) for x in _as_list(m.get("additive_across"))])
    return Spec(domain=raw["domain"], tables=dict(raw.get("tables") or {}), dimensions=dims, metrics=metrics,
                period_notes=(raw.get("period_notes") or "").strip(),
                period_types=[str(x) for x in _as_list(raw.get("period_types"))] or None)


def _yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise SpecError(f"Cannot read {path}: {exc}") from exc


def load_specs(semantic_dir: Path) -> dict[str, Spec]:
    specs = {}
    for f in sorted(Path(semantic_dir).glob("*/metrics.yml")):
        spec = spec_from_dict(_yaml(f))
        specs[spec.domain] = spec
    if not specs:
        raise SpecError(f"No semantic/<domain>/metrics.yml found under {semantic_dir}.")
    return specs


def load_rules(path: Path) -> dict[str, Rule]:
    raw = _yaml(path) or {}
    return {r["id"]: Rule(id=r["id"], name=r.get("name", ""), rule=r.get("rule", ""), value=r.get("value") or {},
                          why=r.get("why", ""), used_by=_as_list(r.get("used_by")),
                          enforced_by=r.get("enforced_by") or {}, status=r.get("status", "proposed"),
                          confirmed=r.get("confirmed"), confirm_with=r.get("confirm_with", ""),
                          assumptions=r.get("assumptions", "")) for r in raw.get("rules", [])}


def load_glossary(path: Path) -> dict[str, Term]:
    raw = _yaml(path) or {}
    return {t["id"]: Term(id=t["id"], term=t.get("term", ""), definition=t.get("definition", ""),
                          synonyms=_as_list(t.get("synonyms")), metrics_using=_as_list(t.get("metrics_using")),
                          rule_refs=_as_list(t.get("rule_refs"))) for t in raw.get("terms", [])}


def load_trees(folder: Path, errors: list[str] | None = None) -> dict[str, QuestionTree]:
    """With `errors`, an unreadable tree file is recorded there and skipped instead of raising."""
    trees = {}
    for f in sorted(Path(folder).glob("*.yml")):
        try:
            t = _yaml(f) or {}
        except SpecError as exc:
            if errors is None:
                raise
            errors.append(str(exc).splitlines()[0] + " | " + " ".join(str(exc).split()[-14:]))
            continue
        trees[t["id"]] = QuestionTree(id=t["id"], question=t.get("question", ""), root_metric=t.get("root_metric", ""),
                                      decompose=_as_list(t.get("decompose")), branches=_as_list(t.get("branches")),
                                      stop_when=t.get("stop_when", ""))
    return trees


def load_registry(semantic_dir: Path, errors: list[str] | None = None) -> Registry:
    sd = Path(semantic_dir)
    return Registry(
        specs=load_specs(sd),
        rules=load_rules(sd / "business_rules.yml") if (sd / "business_rules.yml").exists() else {},
        terms=load_glossary(sd / "glossary.yml") if (sd / "glossary.yml").exists() else {},
        trees=load_trees(sd / "question_trees", errors) if (sd / "question_trees").is_dir() else {})


# --------------------------------------------------------------------------------------- validate_spec
def validate_spec(spec: Spec, registry: Registry | None = None) -> Report:
    """Static checks, no database. With a registry, also question trees, glossary and business-rule references."""
    r = Report()
    d = spec.domain
    for key in TABLE_KEYS:
        t = spec.tables.get(key)
        if not t:
            if key in REQUIRED_TABLE_KEYS:
                r.error(f"[{d}] tables.{key} is missing.")
        elif not TABLE_RE.match(t):
            r.error(f"[{d}] tables.{key} = {t!r} is not a valid [schema.]table identifier.")

    cols: dict[str, str] = {}
    for dim in spec.dimensions.values():
        if not IDENT_RE.match(dim.id) or not IDENT_RE.match(dim.column):
            r.error(f"[{d}] dimension {dim.id!r}: id/column must be a plain identifier.")
        if dim.column in cols:
            r.error(f"[{d}] dimension column {dim.column!r} is used by both {cols[dim.column]!r} and {dim.id!r}.")
        cols[dim.column] = dim.id
        if dim.column in PERIOD_COLUMNS or dim.column == DAILY_DATE_COLUMN:
            r.error(f"[{d}] dimension {dim.id!r} uses the reserved mart column {dim.column!r}.")
        if dim.total_value != TOTAL:
            r.error(f"[{d}] dimension {dim.id!r}: total_value must be {TOTAL!r}, got {dim.total_value!r}.")
        if not dim.depends_on:
            r.error(f"[{d}] dimension {dim.id!r} has no depends_on.")
        _no_currency(r, d, f"dimension {dim.id}", [dim.label, dim.description])

    metric_cols: dict[str, str] = {}
    for m in spec.metrics.values():
        where = f"[{d}] metric {m.id!r}"
        if not spec.has_daily and (m.daily_column or m.daily_only):
            r.error(f"{where}: the domain declares no tables.daily, so a daily_column / daily_only is not allowed.")
        if not IDENT_RE.match(m.id):
            r.error(f"{where}: id must be a plain identifier.")
        for key in REQUIRED_METRIC_KEYS:
            if not getattr(m, key):
                r.error(f"{where}: required key {key!r} is missing or empty.")
        if m.kind not in KINDS:
            r.error(f"{where}: kind must be one of {sorted(KINDS)}, got {m.kind!r}.")
        if m.additivity and m.additivity not in ADDITIVITY:
            r.error(f"{where}: additivity must be one of {sorted(ADDITIVITY)}, got {m.additivity!r}.")
        if m.status and m.status not in STATUSES:
            r.error(f"{where}: status must be one of {sorted(STATUSES)}, got {m.status!r}.")
        for dep in m.depends_on:
            if len(str(dep).split(".")) != 3:
                r.error(f"{where}: depends_on entry {dep!r} must be 'schema.table.column'.")
        _no_currency(r, d, f"metric {m.id}", [m.label, m.unit, m.formula, m.description])
        if m.kind == "period_base":
            if not m.column or not IDENT_RE.match(m.column):
                r.error(f"{where}: period_base needs a plain-identifier 'column'.")
            else:
                if m.column in metric_cols:
                    r.error(f"{where}: column {m.column!r} is already used by metric {metric_cols[m.column]!r}.")
                metric_cols[m.column] = m.id
            if m.additivity == "ratio":
                r.error(f"{where}: a period_base metric cannot have additivity 'ratio'.")
            if m.additivity == "non_additive" and m.daily_column:
                r.error(f"{where}: non_additive metrics must not have a daily_column (daily sums would be wrong).")
            if m.daily_column and not IDENT_RE.match(m.daily_column):
                r.error(f"{where}: daily_column must be a plain identifier.")
            if m.daily_only and not m.daily_column:
                r.error(f"{where}: daily_only needs a daily_column.")
        elif m.kind == "period_ratio":
            if m.additivity != "ratio":
                r.error(f"{where}: a period_ratio metric must have additivity 'ratio'.")
            if m.column or m.daily_column:
                r.error(f"{where}: ratios are never stored: remove column/daily_column.")
            for role, ref in (("numerator", m.numerator), ("denominator", m.denominator)):
                base = spec.metrics.get(ref or "")
                if base is None:
                    r.error(f"{where}: {role} {ref!r} is not a metric of this domain.")
                elif base.kind != "period_base":
                    r.error(f"{where}: {role} {ref!r} must be a period_base metric (ratios of ratios are not allowed).")
                elif base.daily_only:
                    r.error(f"{where}: {role} {ref!r} is daily_only and not in the period mart.")
    if registry is not None:
        r.extend(_validate_references(spec, registry))
    return r


def _no_currency(r: Report, domain: str, what: str, texts: list[str]) -> None:
    for t in texts:
        if t and CURRENCY_RE.search(t):
            r.error(f"[{domain}] {what}: currency symbol found in {t[:60]!r}; money is a price index (BR01).")


def _validate_references(spec: Spec, reg: Registry) -> Report:
    r = Report()
    metric_ids, dim_ids = reg.all_metric_ids(), reg.all_dimension_ids()
    for t in reg.trees.values():
        for m in [t.root_metric, *t.decompose]:
            if m not in metric_ids:
                r.error(f"question tree {t.id!r} uses unknown metric {m!r}.")
        for b in t.branches:
            if b.get("by") not in dim_ids:
                r.error(f"question tree {t.id!r} branches by unknown dimension {b.get('by')!r}.")
    planned: dict[str, list[str]] = {}          # planned-domain metrics are legitimate: warn only, once
    for rule in reg.rules.values():
        for m in rule.used_by:
            if m not in metric_ids:
                planned.setdefault(m, []).append(rule.id)
    for term in reg.terms.values():
        for ref in term.rule_refs:
            if ref not in reg.rules:
                r.error(f"glossary term {term.id!r} references unknown rule {ref!r}.")
        for m in term.metrics_using:
            if m not in metric_ids:
                planned.setdefault(m, []).append(f"term:{term.id}")
    if planned:
        r.warn("rules/glossary mention metrics not built yet (planned domains): "
               + "; ".join(f"{m} <- {sorted(set(v))}" for m, v in sorted(planned.items())))
    return r


# --------------------------------------------------------------------------------------- validate_db
def _columns(conn, table: str) -> set[str]:
    parts = table.split(".")
    schema, name = (parts[0], parts[1]) if len(parts) == 2 else (None, parts[0])
    sql = "SELECT column_name FROM information_schema.columns WHERE table_name = ?"
    params: list[Any] = [name]
    if schema:
        sql += " AND table_schema = ?"
        params.append(schema)
    return {row[0] for row in conn.execute(sql, params).fetchall()}


def validate_db(spec: Spec, conn) -> Report:
    """Every table exists and holds every metric / dimension column the spec promises."""
    r = Report()
    found: dict[str, set[str]] = {}
    for key in TABLE_KEYS:
        if key not in spec.tables or not spec.tables[key]:
            found[key] = set()                      # optional `daily` of a no-daily domain (validate_spec reports the rest)
            continue
        cols = _columns(conn, spec.tables[key])
        if not cols:
            r.error(f"[{spec.domain}] table {spec.tables[key]} ({key}) does not exist in the database.")
        found[key] = cols
    period, daily = found["period"], found["daily"]
    if period:
        for c in PERIOD_COLUMNS:
            if c not in period:
                r.error(f"[{spec.domain}] {spec.tables['period']} lacks contract column {c!r}.")
    if daily and DAILY_DATE_COLUMN not in daily:
        r.error(f"[{spec.domain}] {spec.tables['daily']} lacks contract column {DAILY_DATE_COLUMN!r}.")
    for dim in spec.dimensions.values():
        if period and dim.column not in period:
            r.error(f"[{spec.domain}] dimension {dim.id!r}: column {dim.column!r} missing in {spec.tables['period']}.")
        if dim.always_present and dim.in_daily_mart:
            r.error(f"[{spec.domain}] dimension {dim.id!r}: an always_present (key) dimension cannot be in the daily mart.")
        if dim.in_daily_mart and daily and dim.column not in daily:
            r.error(f"[{spec.domain}] dimension {dim.id!r}: column {dim.column!r} missing in {spec.tables['daily']} "
                    "(set in_daily_mart: false if the daily mart does not carry it).")
    for m in spec.metrics.values():
        if m.column and not m.daily_only and period and m.column not in period:
            r.error(f"[{spec.domain}] metric {m.id!r}: column {m.column!r} missing in {spec.tables['period']}.")
        if m.daily_column and daily and m.daily_column not in daily:
            r.error(f"[{spec.domain}] metric {m.id!r}: daily_column {m.daily_column!r} missing in {spec.tables['daily']}.")
    return r


# --------------------------------------------------------------------------------------- manifest + rules
def validate_definitions(spec: Spec, manifest: Manifest | None) -> Report:
    """Every `depends_on` column (metrics and dimensions) has a definition in dbt's manifest."""
    r = Report()
    if manifest is None:
        r.warn("warehouse/dbt/target/manifest.json not found: depends_on definitions were NOT checked "
               "(run `uv run dbt parse --project-dir warehouse/dbt`).")
        return r
    items = [(f"metric {m.id!r}", m.depends_on) for m in spec.metrics.values()]
    items += [(f"dimension {d.id!r}", d.depends_on) for d in spec.dimensions.values()]
    for what, deps in items:
        for dep in deps:
            if not manifest.has_definition(dep):
                r.error(f"[{spec.domain}] {what}: depends_on {dep!r} has no data definition in the dbt manifest.")
    return r


def _bands(v: Any) -> list[str]:
    return [b["label"] if isinstance(b, dict) else str(b) for b in v or []]


# rule id -> [(dbt var, extractor of the comparable value from the rule's `value`, extractor from the var)]
_same = str
RULE_VAR_CHECKS: dict[str, list[tuple[str, Any, Any]]] = {
    "BR02": [("active_window_days", lambda v: _same(v["days"]), _same)],
    "BR03": [("new_customer_start_date", lambda v: _same(v["start_date"]), _same),
             ("warmup_months", lambda v: _same(v["warmup_months"]), _same)],
    "BR05": [("sales_channel_map", lambda v: {str(k): str(x) for k, x in v.items()},
              lambda x: {str(k): str(y) for k, y in x.items()})],
    "BR06": [("week_start", lambda v: _same(v["week_start"]).lower(), lambda x: _same(x).lower())],
    "BR07": [("age_bands", lambda v: _bands(v["bands"]), _bands)],
    "BR08": [("launch_warmup_weeks", lambda v: _same(v["warmup_weeks"]), _same)],
    "BR09": [("lapsed_window_days", lambda v: _same(v["days"]), _same)],
    "BR10": [("min_visits_for_repeat", lambda v: _same(v["min_visits"]), _same)],
    "BR11": [("preferred_channel_both_min", lambda v: _same(v["both_min"]), _same),
             ("preferred_channel_both_max", lambda v: _same(v["both_max"]), _same)],
    "BR12": [("top_articles_share", lambda v: _same(v["share"]), _same)],
}


def load_dbt_vars(path: Path) -> dict[str, Any]:
    return (_yaml(path) or {}).get("vars") or {}


def validate_rules_vs_vars(rules: dict[str, Rule], dbt_vars: dict[str, Any]) -> Report:
    """Rule values in business_rules.yml must equal the dbt vars that carry them into SQL."""
    r = Report()
    for rid, checks in RULE_VAR_CHECKS.items():
        rule = rules.get(rid)
        if rule is None:
            r.error(f"business rule {rid} is missing from semantic/business_rules.yml.")
            continue
        for var, from_rule, from_var in checks:
            if var not in dbt_vars:
                r.error(f"{rid}: dbt var {var!r} is missing in dbt_project.yml.")
                continue
            try:
                a, b = from_rule(rule.value), from_var(dbt_vars[var])
            except (KeyError, TypeError, AttributeError) as exc:
                r.error(f"{rid}: cannot compare with dbt var {var!r}: {exc!r}.")
                continue
            if a != b:
                r.error(f"{rid}: rule value {a!r} differs from dbt var {var}={b!r}. Change both together "
                        "(business_rules.yml is the source of truth).")
        declared = rule.enforced_by.get("dbt_var")
        if declared and declared not in {c[0] for c in checks} and declared not in dbt_vars:
            r.error(f"{rid}: enforced_by.dbt_var {declared!r} is not a var in dbt_project.yml.")
    return r
