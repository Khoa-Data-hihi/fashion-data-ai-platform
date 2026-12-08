"""Rule-based alerts, deterministic as of the frozen clock (`as_of_date`, docs/design.md section 9).

Shape: {id, rule, severity, title, evidence, cause, action}. Each rule records its own status so one failure does
not block the others. A5/A8/A9 are metric anomalies; A10 watches recommendation quality (reco domain).
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from . import scope as scope_mod
from .db import Database, DatabaseError
from .registry import TOTAL, Spec
from .sql_builders import _q, _table

# A5 scans these certified key metrics in EVERY domain that has them, plus the per-domain extras below.
# To add a metric to A5: put its id under its domain in ALERT_KEY_METRICS (a new domain gets a new key). It must be a
# certified period-mart metric of that domain's semantic YAML, e.g. {"customer": ("new_customers",), "product": ("new_articles",)}.
# A metric id found in several domains is one business metric and is reported once (see `dedupe_scan_plan`).
KEY_METRICS = ("sales", "units", "visits", "active_customers")
ALERT_KEY_METRICS: dict[str, tuple[str, ...]] = {}
PREFERRED_DOMAIN = "sales"     # wins a duplicate metric id outright (sales/units/visits/active_customers)
ANOMALY_METRICS = ("sales", "units")                             # A8 scans these daily series
CHANNEL_SHARE_METRIC = "online_share"                            # A9 scans this ratio
# ALERT SETTINGS, not business rules: the thresholds below tune how sensitive the alerts are. They are deliberately
# Python constants (not in semantic/business_rules.yml, which holds definitions of the business), and are reported in each
# alert's evidence. Change them here, with a test, when the owner wants more or fewer alerts.
WOW_DROP = 0.30                # A5: week-over-week drop of at least 30%
Z_LIMIT = 3.0                  # A8: |z| >= 3
Z_WINDOW_DAYS = 28
Z_MIN_OBS = 14
SHARE_SHIFT_PP = 5.0           # A9: |change in online share| above 5 percentage points
MAX_ALERTS_PER_RULE = 10
A10_DOMAIN = "reco"            # A10 reads this domain's period mart
A10_METRIC = "map_at_12"
A10_LIFT_COLUMN = "lift_vs_popularity_map"   # stored in the reco mart (ratio to the popularity row of the same run/segment)
A10_MODEL, A10_BASELINE = "blend", "popularity"
MAX_A10_SEGMENTS = 20
RcaFn = Callable[[str, str, str, str, str], "dict[str, Any] | None"]    # (domain, metric, period_type, p1, p2) -> analyze_rca

SCOPE_REFUSED_RULES = ("A5", "A8", "A9")   # read totals/(All) rows: refused while a data scope is active
BAD_STATUSES = {"fail": "critical", "error": "critical", "warn": "warning"}
MAX_A2_ALERTS = 20


def alert(rule: str, key: str, severity: str, title: str, evidence: dict[str, Any], cause: str, action: str) -> dict[str, Any]:
    return {"id": f"{rule}:{key}", "rule": rule, "severity": severity, "title": title, "evidence": evidence,
            "cause": cause, "action": action}


def rule_a1(db: Database, specs: dict[str, Spec]) -> list[dict[str, Any]]:
    """Data age against as_of_date. The clock is frozen, so a current dataset is expected and reported as info.

    One alert per source table: several domains' status marts list the same source (transactions, customers,
    articles), which is one fact about the data. The domains that saw it are in `evidence.domains`; when they
    disagree, the oldest latest_at (largest age) is reported."""
    seen: dict[str, dict[str, Any]] = {}
    for spec in specs.values():
        if not spec.has_daily:
            continue     # no-daily domain (reco): its latest_at is a wall-clock write time, not a data date vs the frozen clock
        res = db.query(f"SELECT source, latest_at, as_of_date, row_count FROM {spec.tables['status']} ORDER BY source")
        for source, latest, as_of, rows in res.rows:
            age = (as_of - latest).days
            cur = seen.get(source)
            if cur is None or age > cur["age"]:
                seen[source] = {"latest": latest, "as_of": as_of, "rows": rows, "age": age,
                                "domains": cur["domains"] if cur else []}
            if spec.domain not in seen[source]["domains"]:
                seen[source]["domains"].append(spec.domain)
    out = []
    for source in sorted(seen):
        s = seen[source]
        latest, as_of, rows, age = s["latest"], s["as_of"], s["rows"], s["age"]
        out.append(alert(
            "A1", source, "info" if age == 0 else "warning",
            f"{source}: data through {latest} (frozen clock, {age} days behind as_of_date {as_of})",
            {"domains": sorted(s["domains"]), "source": source, "latest_at": str(latest), "as_of_date": str(as_of),
             "age_days": age, "row_count": rows},
            "The platform clock is frozen at as_of_date (the data is a static snapshot): 'today' always means "
            f"{as_of}." if age == 0 else "latest_at is earlier than the frozen as_of_date: the source ends early.",
            "None needed." if age == 0 else "Rebuild the warehouse or check the ingestion window."))
    return out


def rule_a2(run_results_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """dbt test failures / warnings (and model errors) from warehouse/dbt/target/run_results.json."""
    p = Path(run_results_path)
    if not p.is_file():
        raise FileNotFoundError(f"{p.name} not found: run `uv run dbt build --project-dir warehouse/dbt --target sample`.")
    data = json.loads(p.read_text(encoding="utf-8"))
    results = data.get("results", [])
    counts: dict[str, int] = {}
    alerts = []
    for r in results:
        status = str(r.get("status", "")).lower()
        counts[status] = counts.get(status, 0) + 1
        if status in BAD_STATUSES and len(alerts) < MAX_A2_ALERTS:
            uid = r.get("unique_id", "?")
            failures = r.get("failures")
            alerts.append(alert(
                "A2", uid, BAD_STATUSES[status], f"dbt {uid.split('.')[0]} {status}: {uid.split('.')[-1]}",
                {"unique_id": uid, "status": status, "failures": failures,
                 "generated_at": data.get("metadata", {}).get("generated_at")},
                f"dbt reported '{status}'" + (f" with {failures} failing rows" if failures else "") + ".",
                "Open warehouse/dbt/target/run_results.json, fix the model or data, rebuild."))
    return alerts, {"nodes": len(results), "by_status": counts}


# ------------------------------------------------------------------------------------------ pure detectors
def detect_wow_drops(series: Sequence[tuple[str, float | None]], threshold: float = WOW_DROP) -> list[dict[str, Any]]:
    """Consecutive pairs of a chronological series [(label, value)] whose value fell by `threshold` or more.
    Exactly at the threshold counts; a missing or zero previous value is skipped (no base)."""
    out = []
    for (l0, v0), (l1, v1) in itertools.pairwise(series):
        if v0 is None or v1 is None or v0 <= 0:
            continue
        change = (float(v1) - float(v0)) / float(v0)
        if round(change, 12) <= -threshold:
            out.append({"period": l1, "prev_period": l0, "prev": float(v0), "value": float(v1), "change_pct": change * 100})
    return out


def detect_share_shifts(series: Sequence[tuple[str, float | None]], threshold_pp: float = SHARE_SHIFT_PP) -> list[dict[str, Any]]:
    """Week-over-week moves of a share (fraction) larger than `threshold_pp` percentage points, up or down."""
    out = []
    for (l0, s0), (l1, s1) in itertools.pairwise(series):
        if s0 is None or s1 is None:
            continue
        pp = (float(s1) - float(s0)) * 100.0
        if round(abs(pp), 9) > threshold_pp:
            out.append({"period": l1, "prev_period": l0, "prev": float(s0), "value": float(s1), "change_pp": pp})
    return out


def detect_zscore(days: Sequence[tuple[dt.date, float]], scan_from: dt.date, window: int = Z_WINDOW_DAYS,
                  min_obs: int = Z_MIN_OBS, limit: float = Z_LIMIT) -> list[dict[str, Any]]:
    """Daily z-score against the trailing `window` days BEFORE each day (the day itself is excluded). `days` must be
    chronological and dense (a day without sales is an explicit 0). Needs `min_obs` observations in the window; a window
    with zero standard deviation has no z-score (no alert). Sample standard deviation (n - 1)."""
    out = []
    values = [float(v) for _, v in days]
    for idx, (day, v) in enumerate(days):
        if day < scan_from:
            continue
        hist = values[max(0, idx - window):idx]
        if len(hist) < min_obs:
            continue
        mean = sum(hist) / len(hist)
        var = sum((x - mean) ** 2 for x in hist) / (len(hist) - 1)
        std = math.sqrt(var)
        if std == 0:
            continue
        z = (float(v) - mean) / std
        if abs(z) >= limit:
            out.append({"date": day, "value": float(v), "mean": mean, "std": std, "z": z, "n": len(hist)})
    return out


# ------------------------------------------------------------------------------------------ data access
def data_as_of(db: Database, spec: Spec) -> dt.date:
    row = db.query(f"SELECT max(as_of_date) FROM {_table(spec.tables['status'])}", max_rows=1).rows
    if not row or row[0][0] is None:
        raise ValueError(f"{spec.tables['status']} has no as_of_date.")
    return row[0][0]


def _weekly_series(db: Database, spec: Spec, metric_id: str, as_of: dt.date, n_weeks: int) -> list[tuple[str, float | None, dt.date]]:
    """Last `n_weeks` complete ISO weeks (period_end <= as_of) of a metric at '(All)', chronological."""
    m = spec.metrics[metric_id]
    parts = [spec.metrics[m.numerator], spec.metrics[m.denominator]] if m.is_ratio else [m]
    cols = ", ".join(_q(p.column) for p in parts)
    sql = (f"SELECT period_label, period_end, {cols} FROM {_table(spec.tables['period'])} WHERE period_type = 'week' "
           f"AND breakdown = ? AND period_end <= ? AND NOT is_partial ORDER BY period_sort DESC LIMIT {int(n_weeks)}")
    rows = db.query(sql, [TOTAL, as_of], max_rows=n_weeks).rows
    out = []
    for r in reversed(rows):
        if m.is_ratio:
            v = (float(r[2]) / float(r[3])) if r[2] is not None and r[3] else None
        else:
            v = None if r[2] is None else float(r[2])
        out.append((r[0], v, r[1]))
    return out


def _daily_series(db: Database, spec: Spec, metric_id: str, as_of: dt.date) -> list[tuple[dt.date, float]]:
    """Daily totals of an additive daily metric up to as_of, dense from the first date to the LAST DAY WITH DATA (a day
    inside the data with no rows = 0; days after the data ends are not invented, so an as_of later than the data
    does not turn missing days into zero sales)."""
    col = spec.metrics[metric_id].daily_column
    sql = (f"SELECT {_q('date_day')}, SUM({_q(col)}) FROM {_table(spec.tables['daily'])} WHERE {_q('date_day')} <= ? "
           "GROUP BY 1 ORDER BY 1")
    rows = db.query(sql, [as_of], max_rows=100000).rows
    if not rows:
        return []
    have = {r[0]: float(r[1] or 0) for r in rows}
    out, d, last = [], rows[0][0], rows[-1][0]
    while d <= min(as_of, last):
        out.append((d, have.get(d, 0.0)))
        d += dt.timedelta(days=1)
    return out


def _cause(rca_fn: RcaFn | None, domain: str, metric: str, ptype: str, p1: str, p2: str) -> tuple[str, list[dict[str, Any]], str]:
    """(cause text, compact top-3 drivers, extra caveat text) from analyze_rca; degrades to a plain text."""
    if rca_fn is None:
        return "Root-cause analysis was not run (no analyze_rca available).", [], ""
    try:
        res = rca_fn(domain, metric, ptype, p1, p2)
    except Exception as exc:                    # noqa: BLE001 - an RCA failure must not hide the alert
        return f"analyze_rca could not run: {type(exc).__name__}: {exc}", [], ""
    if not res:
        return "analyze_rca returned nothing.", [], ""
    from .rca import compact_drivers
    top = compact_drivers(res, 3)
    kpi = res.get("kpi_split") or {}
    parts = [f"{d['dimension']}={d['value']} (explains {d['explains_pct']:.0f}% of the change)" for d in top]
    text = f"analyze_rca {p1} -> {p2}: " + ("; ".join(parts) if parts else "no dominant segment")
    if kpi.get("applicable") and kpi.get("drivers"):
        k = kpi["drivers"][0]
        text += f". KPI split: largest driver {k['driver']} (explains {k['explains_pct']:.0f}% of the change)"
    br05 = any("BR05" in c for c in res.get("caveats", []))
    if br05:
        text += ". Channel mapping BR05 is assumed, not confirmed."
    return text.rstrip(".") + ".", top, "BR05" if br05 else ""


def _eligible(spec: Spec, names: Sequence[str], certified_only: bool) -> list[str]:
    return [n for n in names if n in spec.metrics and spec.metrics[n].status != "deprecated"
            and (not certified_only or spec.metrics[n].status == "certified")]


def dedupe_scan_plan(specs: dict[str, Spec], wanted: dict[str, Sequence[str]], certified_only: bool
                     ) -> list[tuple[Spec, list[str]]]:
    """[(spec, metric ids to scan)] with every business metric once.

    The same metric id in several domains (sales and units exist in sales AND product) is one business metric: it is
    reported only in the domain with the richest dimensions, so one drop never raises two alerts. Rule: the `sales` domain
    wins; otherwise the domain with the most dimensions; a tie goes to the alphabetically first domain. A metric listed in
    one domain only (customer.new_customers, product.new_articles) is always kept. `wanted` is domain -> metric ids
    (KEY_METRICS + ALERT_KEY_METRICS); domains missing from `specs` are ignored."""
    have = {d: _eligible(specs[d], names, certified_only) for d, names in wanted.items() if d in specs}
    owners: dict[str, list[str]] = {}
    for d, ids in have.items():
        for mid in ids:
            owners.setdefault(mid, []).append(d)

    def rank(d: str) -> tuple[int, int, str]:
        return (0 if d == PREFERRED_DOMAIN else 1, -len(specs[d].dimensions), d)

    winner = {mid: min(ds, key=rank) for mid, ds in owners.items()}
    return [(specs[d], [m for m in ids if winner[m] == d]) for d, ids in have.items()]


def _a5_wanted(specs: dict[str, Spec]) -> dict[str, tuple[str, ...]]:
    return {d: tuple(dict.fromkeys([*KEY_METRICS, *ALERT_KEY_METRICS.get(d, ())])) for d in specs}


def _rule_ctx(specs: dict[str, Spec], names: Sequence[str], certified_only: bool):
    """Per spec the eligible metric ids of `names`, with duplicates across domains collapsed (`dedupe_scan_plan`)."""
    return dedupe_scan_plan(specs, {d: names for d in specs}, certified_only)


# ------------------------------------------------------------------------------------------ A5, A8, A9
def rule_a5(db: Database, specs: dict[str, Spec], as_of: dt.date | None = None, lookback_weeks: int = 8,
            rca_fn: RcaFn | None = None, certified_only: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A5: complete-week drop of 30% or more on a certified key metric, from the period mart '(All)' rows.
    Metrics are KEY_METRICS plus ALERT_KEY_METRICS extras; a metric id in several domains is reported once (see `dedupe_scan_plan`)."""
    alerts, scanned = [], []
    for spec, have in dedupe_scan_plan(specs, _a5_wanted(specs), certified_only):
        cutoff = as_of or data_as_of(db, spec)
        for mid in have:
            if not spec.metrics[mid].in_period_mart:
                continue
            scanned.append(f"{spec.domain}.{mid}")
            series = _weekly_series(db, spec, mid, cutoff, lookback_weeks + 1)
            for hit in detect_wow_drops([(lab, v) for lab, v, _ in series]):
                cause, top, _ = _cause(rca_fn, spec.domain, mid, "week", hit["prev_period"], hit["period"])
                drop = -hit["change_pct"]
                alerts.append(alert(
                    "A5", f"{spec.domain}.{mid}.{hit['period']}", "critical" if drop >= 50 else "warning",
                    f"{spec.metrics[mid].label or mid} fell {drop:.1f}% week over week ({hit['prev_period']} to {hit['period']})",
                    {"domain": spec.domain, "metric": mid, "period": hit["period"], "prev_period": hit["prev_period"],
                     "prev": round(hit["prev"], 4), "value": round(hit["value"], 4), "change_pct": round(hit["change_pct"], 2),
                     "threshold_pct": -WOW_DROP * 100, "as_of_date": str(cutoff), "top_drivers": top},
                    cause, f"Check {mid} for {hit['period']} with analyze_rca(metric='{mid}', period_type='week', "
                           f"p1='{hit['prev_period']}', p2='{hit['period']}'); confirm whether the drop is an operational "
                           "event (closure, outage) or a data gap, then brief the metric owner."))
    return alerts, {"metrics_scanned": scanned, "lookback_weeks": lookback_weeks}


def rule_a8(db: Database, specs: dict[str, Spec], as_of: dt.date | None = None, lookback_weeks: int = 8,
            rca_fn: RcaFn | None = None, certified_only: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A8: daily total outside |z| >= 3 of the trailing 28 days (>= 14 observations), scanned over the lookback."""
    found, scanned, capped_series = [], [], []
    for spec, have in _rule_ctx(specs, ANOMALY_METRICS, certified_only):
        cutoff = as_of or data_as_of(db, spec)
        for mid in have:
            m = spec.metrics[mid]
            if not (m.in_daily_mart and m.additivity == "additive"):
                continue
            scanned.append(f"{spec.domain}.{mid}")
            days = _daily_series(db, spec, mid, cutoff)
            data_end = days[-1][0] if days else cutoff
            capped = cutoff > data_end
            scan_from = min(cutoff, data_end) - dt.timedelta(days=lookback_weeks * 7 - 1)
            if capped:
                capped_series.append(f"{spec.domain}.{mid}")
            for hit in detect_zscore(days, scan_from):
                found.append((spec, mid, cutoff, hit, data_end))
    found.sort(key=lambda t: -abs(t[3]["z"]))
    alerts = []
    for spec, mid, cutoff, hit, data_end in found[:MAX_ALERTS_PER_RULE]:
        day: dt.date = hit["date"]
        y, w, _ = day.isocalendar()
        wk, prev = f"{y}-W{w:02d}", (day - dt.timedelta(days=7)).isocalendar()
        prev_wk = f"{prev[0]}-W{prev[1]:02d}"
        cause, top, _ = _cause(rca_fn, spec.domain, mid, "week", prev_wk, wk)
        cause = f"Week of the day vs the week before. {cause}"
        alerts.append(alert(
            "A8", f"{spec.domain}.{mid}.{day}", "critical" if abs(hit["z"]) >= 5 else "warning",
            f"{mid} on {day} is {hit['z']:+.1f} standard deviations from the trailing {Z_WINDOW_DAYS} days",
            {"domain": spec.domain, "metric": mid, "date": str(day), "value": round(hit["value"], 4),
             "trailing_mean": round(hit["mean"], 4), "trailing_std": round(hit["std"], 4), "z": round(hit["z"], 2),
             "observations": hit["n"], "as_of_date": str(cutoff), "series_end": str(data_end),
             "series_capped_at_data_end": cutoff > data_end, "top_drivers": top},
            cause, f"Check whether {day} is a closure, promotion or data gap; compare with analyze_rca for {wk} vs "
                   f"{prev_wk}. A level shift (several flagged days in a row) means a new baseline, not a one-off."))
    return alerts, {"metrics_scanned": scanned, "anomalies_found": len(found), "reported": len(alerts),
                    "window_days": Z_WINDOW_DAYS, "min_observations": Z_MIN_OBS,
                    "series_capped_at_data_end": capped_series}


def rule_a9(db: Database, specs: dict[str, Spec], as_of: dt.date | None = None, lookback_weeks: int = 8,
            rca_fn: RcaFn | None = None, certified_only: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A9: weekly online share moved more than 5 percentage points week over week (channel-mix shift)."""
    alerts, scanned = [], []
    for spec, have in _rule_ctx(specs, (CHANNEL_SHARE_METRIC,), certified_only):
        cutoff = as_of or data_as_of(db, spec)
        for mid in have:
            m = spec.metrics[mid]
            if not (m.is_ratio and all(spec.metrics[p].in_period_mart for p in (m.numerator, m.denominator))):
                continue
            scanned.append(f"{spec.domain}.{mid}")
            series = _weekly_series(db, spec, mid, cutoff, lookback_weeks + 1)
            for hit in detect_share_shifts([(lab, v) for lab, v, _ in series]):
                cause, top, _ = _cause(rca_fn, spec.domain, mid, "week", hit["prev_period"], hit["period"])
                alerts.append(alert(
                    "A9", f"{spec.domain}.{mid}.{hit['period']}", "critical" if abs(hit["change_pp"]) >= 15 else "warning",
                    f"{m.label or mid} moved {hit['change_pp']:+.1f} percentage points week over week "
                    f"({hit['prev_period']} to {hit['period']})",
                    {"domain": spec.domain, "metric": mid, "period": hit["period"], "prev_period": hit["prev_period"],
                     "prev_share_pct": round(hit["prev"] * 100, 2), "share_pct": round(hit["value"] * 100, 2),
                     "change_pp": round(hit["change_pp"], 2), "threshold_pp": SHARE_SHIFT_PP, "as_of_date": str(cutoff),
                     "top_drivers": top},
                    cause + " Channel mapping BR05 is assumed, not confirmed." if "BR05" not in cause else cause,
                    "Split the shift with analyze_rca (mix vs rate): a share rising because the other channel shrank is "
                    "a mix effect, not online growth. Confirm the channel mapping (BR05) before acting."))
    return alerts, {"metrics_scanned": scanned, "lookback_weeks": lookback_weeks}


# ------------------------------------------------------------------------------------------ A10
def detect_reco_underperformance(blend: float | None, baseline: float | None) -> dict[str, Any] | None:
    """A10 core (pure): the blend scores below the popularity baseline. Returns the evidence, or None when it does not fire
    (blend >= baseline, equal does not fire) or when a score is missing (the caller reports 'no data')."""
    if blend is None or baseline is None:
        return None
    if float(blend) < float(baseline):
        return {"blend_map_at_12": float(blend), "popularity_map_at_12": float(baseline),
                "gap": float(blend) - float(baseline),
                "lift_vs_popularity": (float(blend) / float(baseline)) if baseline else None}
    return None


def shape_weak_segments(rows: Sequence[Sequence[Any]], dim_columns: Sequence[str], columns: Sequence[str]
                        ) -> list[dict[str, Any]]:
    """Segments (rows with a breakdown other than '(All)') whose lift vs popularity is below 1, weakest first.
    `rows` follow `columns`; the segment value is read from the column named by the row's `breakdown`."""
    out = []
    for raw in rows:
        r = dict(zip(columns, raw, strict=True))
        lift = r.get(A10_LIFT_COLUMN)
        if lift is None or float(lift) >= 1.0 or r["breakdown"] == TOTAL or r["breakdown"] not in dim_columns:
            continue
        out.append({"breakdown": r["breakdown"], "segment": r[r["breakdown"]], "customers": r.get("customers_evaluated"),
                    "map_at_12": round(float(r[A10_METRIC]), 6), "lift_vs_popularity_map": round(float(lift), 4)})
    out.sort(key=lambda x: (x["lift_vs_popularity_map"], x["breakdown"], str(x["segment"])))
    return out


def rule_a10(db: Database, specs: dict[str, Spec], certified_only: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A10: in the latest evaluation period of the reco period mart, the blend's overall MAP@12 is below the popularity
    baseline's (breakdown '(All)'). Severity warning. `evidence` in the rule detail always lists the segments where the
    blend's lift vs popularity is below 1 (informational, also when A10 does not fire). Empty or missing reco marts give
    status 'no data', never an error."""
    spec = specs.get(A10_DOMAIN)
    if spec is None:
        return [], {"status": "no data", "reason": f"domain {A10_DOMAIN!r} is not in the semantic layer"}
    metric = spec.metrics.get(A10_METRIC)
    if metric is None or not metric.column:
        return [], {"status": "no data", "reason": f"metric {A10_METRIC!r} is not defined in domain {A10_DOMAIN!r}"}
    if certified_only and metric.status != "certified":
        return [], {"status": "skipped", "reason": f"{A10_METRIC} is {metric.status}, not certified (certified-only mode)"}
    model_col = next((k.column for k in spec.key_dimensions()), "model")
    table = _table(spec.tables["period"])
    dim_cols = [d.id for d in spec.dimensions.values() if not d.always_present]
    try:
        latest = db.query(f"SELECT run_id, period_label, period_end FROM {table} ORDER BY period_sort DESC, run_id DESC LIMIT 1",
                          max_rows=1).rows
        if not latest:
            return [], {"status": "no data", "reason": "the reco period mart is empty (run reco.evaluate and dbt build -s tag:reco)"}
        run_id, label, period_end = latest[0]
        overall = db.query(
            f"SELECT {_q(model_col)}, {_q(metric.column)} FROM {table} WHERE run_id = ? AND breakdown = ? "
            f"AND {_q(model_col)} IN (?, ?)", [run_id, TOTAL, A10_MODEL, A10_BASELINE], max_rows=4).rows
        scores = {m: v for m, v in overall}
        if scores.get(A10_MODEL) is None or scores.get(A10_BASELINE) is None:
            return [], {"status": "no data", "run_id": run_id,
                        "reason": f"the latest run has no overall (breakdown '(All)') {A10_MODEL} and {A10_BASELINE} rows"}
        evidence: list[dict[str, Any]] = []
        if dim_cols:
            cols = ["breakdown", *[_q(c) for c in dim_cols], _q(metric.column), "customers_evaluated", _q(A10_LIFT_COLUMN)]
            res = db.query(f"SELECT {', '.join(cols)} FROM {table} WHERE run_id = ? AND {_q(model_col)} = ? "
                           f"AND breakdown <> ? AND {_q(A10_LIFT_COLUMN)} < 1", [run_id, A10_MODEL, TOTAL],
                           max_rows=500)
            evidence = shape_weak_segments(res.rows, dim_cols, res.columns)
    except DatabaseError as exc:
        return [], {"status": "no data", "reason": f"reco marts not readable: {exc}"}
    hit = detect_reco_underperformance(scores[A10_MODEL], scores[A10_BASELINE])
    detail = {"run_id": run_id, "evaluation_period": label, "blend_map_at_12": round(float(scores[A10_MODEL]), 6),
              "popularity_map_at_12": round(float(scores[A10_BASELINE]), 6), "fired": hit is not None,
              "segments_below_popularity": len(evidence), "evidence": evidence[:MAX_A10_SEGMENTS]}
    if hit is None:
        return [], detail
    alert_ = alert(
        "A10", f"{A10_DOMAIN}.{A10_MODEL}_vs_{A10_BASELINE}.{run_id}", "warning",
        f"{A10_MODEL} MAP@12 ({hit['blend_map_at_12']:.4f}) is below {A10_BASELINE} ({hit['popularity_map_at_12']:.4f}) "
        f"in evaluation {label}",
        {"domain": A10_DOMAIN, "run_id": run_id, "evaluation_period": label, "period_end": str(period_end),
         "blend_map_at_12": round(hit["blend_map_at_12"], 6), "popularity_map_at_12": round(hit["popularity_map_at_12"], 6),
         "lift_vs_popularity": None if hit["lift_vs_popularity"] is None else round(hit["lift_vs_popularity"], 4),
         "weak_segments": evidence[:MAX_A10_SEGMENTS]},
        "The blend, which should add repurchase and bought-together signals to popularity, ranks the validation week's "
        "purchases worse than the plain popularity baseline. Evaluation is offline on one hold-out week.",
        "Check query_metrics(['map_at_12'], 'validation_window', breakdown='age_band'|'activity_level'|'customer_type', "
        "domain='reco') for the weak segments, review the blend weights in reco/config.yml with the owner, and re-run "
        "reco.evaluate. Do not ship the blend until it beats popularity.")
    return [alert_], detail


def evaluate_alerts(db: Database, specs: dict[str, Spec], run_results_path: Path, *, as_of: dt.date | str | None = None,
                    lookback_weeks: int = 8, rca_fn: RcaFn | None = None, certified_only: bool = True) -> dict[str, Any]:
    """Run every rule; a failing rule is reported in `rules` and does not stop the others.
    `as_of` defaults to the data's as_of_date; A5/A8/A9 scan the last `lookback_weeks` complete ISO weeks before it."""
    if isinstance(as_of, str):
        try:
            as_of = dt.date.fromisoformat(as_of.strip())
        except ValueError as exc:
            raise ValueError(f"as_of must be an ISO date YYYY-MM-DD, got {as_of!r}.") from exc
    if not isinstance(lookback_weeks, int) or not 1 <= lookback_weeks <= 52:
        raise ValueError(f"lookback_weeks must be an integer between 1 and 52, got {lookback_weeks!r}.")
    alerts: list[dict[str, Any]] = []
    rules: dict[str, Any] = {}
    kw = {"as_of": as_of, "lookback_weeks": lookback_weeks, "rca_fn": rca_fn, "certified_only": certified_only}
    scoped = bool(scope_mod.current_scope())
    plan = (("A1", lambda: (rule_a1(db, specs), {})), ("A2", lambda: rule_a2(run_results_path)),
            ("A5", lambda: rule_a5(db, specs, **kw)), ("A8", lambda: rule_a8(db, specs, **kw)),
            ("A9", lambda: rule_a9(db, specs, **kw)), ("A10", lambda: rule_a10(db, specs, certified_only)))
    for rule, fn in plan:
        if scoped and rule in SCOPE_REFUSED_RULES:
            rules[rule] = {"status": "refused: data scope active", "alerts": 0,
                           "reason": f"{rule} reads totals across all segments, which a data scope (FDP_SCOPE) does not allow."}
            continue
        try:
            found, detail = fn()
            alerts += found
            rules[rule] = {"status": "ok", "alerts": len(found), **detail}
        except FileNotFoundError as exc:
            rules[rule] = {"status": "skipped", "reason": str(exc)}
        except Exception as exc:                    # noqa: BLE001 - one rule must not block the others
            rules[rule] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    data_asof = next((a["evidence"]["as_of_date"] for a in alerts if a["rule"] == "A1"), None)
    return {"as_of_date": str(as_of) if as_of else data_asof, "data_as_of_date": data_asof,
            "clock": "frozen: alerts are evaluated as of as_of_date, not today", "lookback_weeks": lookback_weeks,
            "alerts": alerts, "rules": rules, "not_yet_implemented": []}


def main(argv: list[str] | None = None) -> int:
    """`python -m fdp_mcp.alerts [--as-of YYYY-MM-DD]`: evaluate every rule and save a snapshot.

    Writes `var/alerts/snapshot.json` (used by the Airflow `alerts_snapshot` task) and prints a one-line
    summary per alert. Exit code 0 even when alerts fire: firing is a result, not a failure.
    """
    import argparse
    import json

    from . import env, server

    parser = argparse.ArgumentParser(prog="python -m fdp_mcp.alerts")
    parser.add_argument("--as-of", default=None, help="evaluate as of this date (default: the data's as-of date)")
    args = parser.parse_args(argv)
    result = server.list_alerts(as_of=args.as_of)
    out = env.load_settings().repo_root / "var" / "alerts" / "snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    alerts = result.get("alerts", [])
    print(f"{len(alerts)} alert(s); snapshot written to {out}")
    for alert in alerts:
        print(f"  [{alert.get('severity')}] {alert.get('rule')}: {alert.get('title')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
