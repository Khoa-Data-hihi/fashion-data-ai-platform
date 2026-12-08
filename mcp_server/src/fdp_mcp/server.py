"""fdp MCP server (stdio). `python -m fdp_mcp.server` serves; `--check` validates; `--list-tools` prints the tools.

Tool descriptions are written for an LLM reader: when to use, when NOT to, and the rules.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import analysis as A
from . import customers as C
from . import search as S
from . import tools as T

INSTRUCTIONS = (
    "Governed semantic layer of the fashion data platform (H&M sample data, domain 'sales'). Answers come from "
    "gold marts through fixed tools; you never write SQL. Workflow: list_metrics -> (list_periods) -> "
    "query_metrics for period values or query_daily for trends -> get_breakdown / get_trend / compare_periods for "
    "analysis -> analyze_rca for 'why did X change' (see get_question_tree) -> explain_metric / get_business_rules "
    "for definitions. One customer: recommend_for_customer (top-12 list with reasons) and get_customer_profile "
    "(purchase aggregates). Background and playbooks: search_knowledge; products by description: search_articles and "
    "similar_articles (local search indexes: read `index_status` in their results). Domain 'reco' (recommendation quality: MAP@12 per model and segment) has no daily grain: use "
    "query_metrics with period_type 'validation_window'.\n"
    "Rules: (1) Never add up breakdown rows; the total is the row with breakdown '(All)' (distinct counts such as "
    "active_customers and visits do not add up). (2) Always state the period (or date range), the breakdown and the "
    "data_through date. (3) Money is a PRICE INDEX, not a currency: never write a currency symbol or name. "
    "(4) Sales are gross; there is no net sales (BR01): say so if asked. (5) The channel mapping 1=Store, 2=Online (BR05) "
    "is ASSUMED until confirmed: every answer involving sales_channel, online_sales, store_sales, online_share or "
    "store_share must carry that caveat (tool results include it in `notes`; repeat it). (6) Label draft metrics as "
    "draft; the server refuses them while FDP_REQUIRE_CERTIFIED=true. (7) The clock is frozen: 'today' is the "
    "as_of_date (2020-09-22). (8) Decline questions the data cannot answer: web or app conversion and traffic, "
    "region or location (only a hashed postal code), discounts, margin, returns, and causal claims (you may describe "
    "what changed and which segments moved, not why). (9) Tool errors list the valid options: read them and retry."
)

mcp = MCPServer(name="fdp", instructions=INSTRUCTIONS)
TOOL_NAMES: list[str] = []


def tool(fn: Callable[..., Any]) -> Callable[..., Any]:
    TOOL_NAMES.append(fn.__name__)
    return mcp.tool()(fn)


@tool
def list_metrics(domain: str = "sales") -> dict:
    """Catalog of metrics and dimensions of a domain: id, label, unit, additivity, status (draft/certified), which tool
    can query each metric, valid dimension values, and the rules for reading the marts. Call this FIRST to learn valid
    metric and dimension ids. Do not use it to get numbers (use query_metrics / query_daily)."""
    return T.list_metrics(domain)


@tool
def list_periods(domain: str = "sales", period_type: str = "week") -> dict:
    """Reporting periods that exist: period_type 'week' (ISO weeks, Monday start, labels like '2020-W12'), 'month'
    ('2020-03') or 'ltd' (life to date, label 'LTD'), with start/end dates and is_partial flags. Use it to find valid
    labels for query_metrics and to spot partial periods. Not for numbers."""
    return T.list_periods(domain, period_type)


@tool
def query_metrics(metrics: list[str], period_type: str, periods: list[str] | None = None, breakdown: str | None = None,
                  filters: dict[str, list[str]] | None = None, domain: str = "sales") -> dict:
    """Metric values per period (ltd | week | month), from the period mart. Use for 'how much / how many in period X'
    and for splits by ONE dimension. breakdown omitted = the total row ('(All)'); breakdown='<dimension id>' = one row
    per value of that single dimension (see list_metrics). `filters` ({dimension: [values]}) may only restrict the
    breakdown dimension. Ratios (average item price, online share, ...) are recomputed from the same row's parts and
    returned as fractions (percent metrics also carry a `display` string). Rules: never sum breakdown rows; the total
    is the '(All)' row; cite period and data_through; flag is_partial periods. A combination of two dimensions is NOT
    available here (the call is refused): use query_daily for additive metrics. For weekly trends use query_daily
    with grain='week'. Draft metrics are refused while certification is required; refusals list what is available."""
    return T.query_metrics(metrics, period_type, periods, breakdown, filters, domain)


@tool
def query_daily(metrics: list[str], start_date: str, end_date: str, grain: str = "day", group_by: list[str] | None = None,
                filters: dict[str, list[str]] | None = None, domain: str = "sales") -> dict:
    """Additive metrics (sales, units) summed over any date range from the daily mart, bucketed by grain 'day',
    'week' (ISO, Monday start) or 'month', optionally grouped by several daily dimensions (sales_channel, index_group,
    garment_group, age_band, club_member_status) and filtered with {dimension: [values]}. Use for trends, ranges that
    are not whole periods, and combinations of dimensions. Refuses non-additive metrics (active_customers, visits:
    use query_metrics), ratios (query their parts and divide) and period-only metrics. Dates are ISO YYYY-MM-DD and
    must lie within the data (to data_through). Edge buckets of week/month grain may be partial. Cite the range and
    data_through."""
    return T.query_daily(metrics, start_date, end_date, grain, group_by, filters, domain)


@tool
def get_data_status(domain: str = "sales") -> dict:
    """Freshness and size of the domain's sources: latest_at, as_of_date, row counts (source and gold). Use it to cite
    how recent the data is and to explain that the clock is frozen at as_of_date. Not for business numbers."""
    return T.get_data_status(domain)


@tool
def explain_metric(metric: str, domain: str = "sales") -> dict:
    """Full explanation of one metric: definition, formula, unit, additivity, status, the source columns it depends on
    with their data definitions, the business rules it uses (with values and whether they are confirmed), caveats,
    glossary terms and question trees. Use it when asked 'what does X mean / how is X computed / can I trust X'."""
    return T.explain_metric(metric, domain)


@tool
def list_alerts(as_of: str | None = None, lookback_weeks: int = 8) -> dict:
    """Rule-based alerts, deterministic as of the frozen as_of_date (or of `as_of`, ISO date, for a replay): A1 data age,
    A2 dbt test failures, A5 week-over-week drop of 30% or more on certified key metrics (sales, units, visits,
    active_customers), A8 daily sales/units more than 3 standard deviations from the trailing 28 days, A9 online share
    moving more than 5 percentage points week over week, A10 the recommendation blend scoring below the popularity
    baseline on MAP@12 in the latest evaluation (with the segments below popularity as evidence, even when it does not fire). A5/A8/A9 scan the last `lookback_weeks` (default 8) complete ISO
    weeks and carry the top drivers from analyze_rca as `cause`. Each alert has id, rule, severity, title, evidence,
    cause, action; each rule reports its own status. Alerts involving channels carry the BR05 caveat (assumed mapping)."""
    return T.list_alerts(as_of, lookback_weeks)


@tool
def get_breakdown(metric: str, period_type: str, period: str | None = None, dims: list[str] | None = None,
                  domain: str = "sales") -> dict:
    """One metric in ONE period split by one or more dimensions (dims), ranked, with share of total for additive
    metrics. One dimension: exact values from the period mart (any metric, including active_customers and visits).
    Two or more dimensions: aggregated from the daily mart over the period's dates; allowed only for additive metrics
    (sales, units) and ratios whose numerator and denominator are both additive daily metrics (avg_item_price); visits,
    active_customers and channel-split ratios are refused with the single-dimension alternative. Ratios are recomputed
    from summed parts, never averaged. period_type week|month|ltd, period like '2020-W14' or '2020-03'. Do not use for
    time series (get_trend) or for 'why' questions (analyze_rca)."""
    return A.get_breakdown(metric, period_type, period, dims, domain)


@tool
def get_trend(metric: str, grain: str, start: str, end: str, dim: str | None = None, domain: str = "sales") -> dict:
    """Time series of one metric between two ISO dates at grain day, week (ISO, Monday start) or month, optionally split
    by ONE dimension, plus min, max, last and the largest period-over-period change per series. Additive metrics (and
    ratios of additive parts) come from the daily mart; non-additive ones (visits, active_customers) and period-only
    metrics (online_share, ...) come from the period mart and need grain week or month (grain day is refused). Edge
    buckets are flagged partial_bucket. Use for 'how did X evolve'; use compare_periods for two points."""
    return A.get_trend(metric, grain, start, end, dim, domain)


@tool
def compare_periods(metric: str, period_type: str, p1: str, p2: str, dim: str | None = None, domain: str = "sales") -> dict:
    """Two periods of the same type (week or month) side by side: values, absolute and percent change, optionally per
    value of ONE dimension. For additive metrics rows are ranked by absolute contribution to the total change and carry
    contribution_pct (they add up to 100%); for ratios and distinct counts rows are ranked by absolute change without
    shares. p1 is the base, p2 the comparison (change = p2 - p1). Use analyze_rca when asked WHY it changed."""
    return A.compare_periods(metric, period_type, p1, p2, dim, domain)


@tool
def analyze_rca(metric: str, period_type: str, p1: str, p2: str, tree: str | None = None, dims: list[str] | None = None,
                domain: str = "sales") -> dict:
    """Root-cause analysis of a change between two periods (p1 = base, p2 = comparison). Descriptive, not causal: it
    ranks which segments moved. Additive metrics: per dimension, each value's signed contribution to the total change
    (sums to 100%, residual reported). Ratio metrics: mix-vs-rate split per value (rate = the value's own ratio moved,
    mix = its weight moved; sums exactly to the change of the ratio); dimensions whose denominator is not additive are
    skipped with the reason. When the metric's question tree has a decomposition (sales = customers x visits per customer
    x items per visit x average item price) it returns an exact log-mean (LMDI) KPI split. For additive metrics it also
    drills down the tree branches (stops when one value explains 80% or at depth 3). `dims` default to the tree branches.
    Returns branches, kpi_split, drilldown, stopped_because, caveats (including the assumed channel mapping BR05) and
    data_through. Use get_question_tree to see the tree first; cite caveats in the answer."""
    return A.analyze_rca(metric, period_type, p1, p2, tree, dims, domain)


@tool
def get_question_tree(id: str) -> dict:
    """A business question tree (why_sales_changed, why_online_share_changed, why_active_customers_changed,
    where_reco_underperforms, ...): the root
    metric, the KPI decomposition, the ordered branch dimensions with their questions and the stop rule, validated
    against the semantic layer. Use it to plan an analysis before analyze_rca; unknown ids list the valid ones."""
    return A.get_question_tree(id)


@tool
def describe_table(table: str) -> dict:
    """Data dictionary of a table ('silver.transactions', 'gold.mart_sales_metrics_period', or a unique bare name):
    description and every column with type, definition, unit and caveat. Use it for 'what is in table X'. Returns
    definitions only, never data rows."""
    return T.describe_table(table)


@tool
def describe_column(table: str, column: str) -> dict:
    """Definition of one column (meaning, type, unit, allowed values, caveat) and which metrics and dimensions depend on
    it. Use it for 'what does column X mean' or 'which metrics use X'. Returns definitions only, never data rows."""
    return T.describe_column(table, column)


@tool
def get_business_rules(topic: str | None = None) -> dict:
    """Business rules BR01..BR10 (the business notebook): rule, value, why, metrics that use it, enforcement and status,
    plus `confirmed: false` for assumed rules (the channel mapping BR05). `topic` matches an id ('BR05'), a word
    ('active', 'channel', 'week') or a metric id. Use it when a question depends on a company choice (what is active,
    what is a visit, net vs gross sales). Omit topic to list all."""
    return T.get_business_rules(topic)


@tool
def recommend_for_customer(customer_id: str, k: int = 12) -> dict:
    """Top recommendations for ONE customer from the precomputed serving run of the 'blend' baseline (popularity,
    age-band popularity, repurchase and bought-together fused). Each item has rank, article_id, score (comparable only
    inside this customer's list), `reason` (the baseline that contributed most) and article attributes (product name,
    product type, product group, index group, colour group, department; no images). Also returns as_of_date, model,
    run_id and data_through. customer_id is the FULL 64-character customer hash; k is 1..12 (default 12). An unknown id
    is refused with what to check: no customer is guessed and no list is made up. Customers with no purchase history
    get an age-band popularity list (say so). Say it is a baseline recommender; do not promise purchases. For how good
    the recommender is overall, use query_metrics(domain='reco'). Returns this customer's data only."""
    return C.recommend_for_customer(customer_id, k)


@tool
def get_customer_profile(customer_id: str) -> dict:
    """Aggregated purchase profile of ONE customer (no raw purchase lines): first and last purchase date, days since the
    last purchase at as_of_date, visits (customer x day x channel) and lines, sales (price index, not currency), the
    channel split with preferred_channel, age_band, club_member_status, fashion_news_frequency, the top 3 product groups,
    index groups and colour groups by share of the customer's sales, and flags: is_new_customer_reportable (BR03), is_active
    (purchase in the last N days, BR02) and is_lapsed (none in the last N days, BR09) with the thresholds used. Channel
    fields carry the assumed-mapping caveat BR05: repeat it. customer_id is the FULL 64-character hash; an unknown id is
    refused with what to check. Use it to explain or contextualise recommend_for_customer. Not for segment-level numbers
    (use query_metrics)."""
    return C.get_customer_profile(customer_id)


@tool
def search_knowledge(query: str, k: int = 5, kind: str | None = None) -> dict:
    """Search the business knowledge base (local BM25 + embedding index): playbooks, domain docs, the problem-statement
    question bank, data-discovery notes, metric and glossary entries, business rules, question trees and dbt column
    definitions. Returns chunks with `source` (path + anchor: cite it), `kind`, a snippet (<= 400 characters) and a
    score. Use it for background and 'how do we usually analyse X' (playbooks), or when you do not know the exact
    metric or rule id. For the definition of a known metric use explain_metric FIRST; for rules use get_business_rules.
    NOT for numbers (use query_metrics / query_daily) and not for products (search_articles). `kind` optionally
    restricts to metric | term | rule | tree | doc | playbook | question | column. k is 1..20. Always read
    `index_status`: it names the backend that answered (embeddings or BM25 only) and warns when the index is missing or
    stale, with the command to rebuild it."""
    return S.search_knowledge(query, k, kind)


@tool
def search_articles(query: str, filters: dict[str, str | list[str]] | None = None, k: int = 10) -> dict:
    """Find articles of the product catalogue from a free-text description ('black wide-leg trousers', 'linen summer
    dress'), by semantic plus keyword search over name, hierarchy, colour and description. Optional exact `filters`:
    index_group, product_group, product_type, colour_group (one value or a list; matched case-insensitively against the
    catalogue; an unknown value is refused with the closest valid ones). Returns attributes only (article_id as TEXT with
    its leading zero, product name, type, groups, department, colour, score): no images and no sales figures. NOT for
    numbers about sales or customers (use query_metrics / get_breakdown) and not for definitions (explain_metric,
    search_knowledge). k is 1..50. Check `index_status` in the result."""
    return S.search_articles(query, filters, k)


@tool
def similar_articles(article_id: str, k: int = 10) -> dict:
    """Articles most similar to one article, by text embedding of its name, attributes and description (BM25 text
    similarity when the index has no embeddings). The article itself is never returned. article_id is the 10-character
    text id with its leading zero (a shorter digit string is zero-padded; an unknown id is refused with what to check).
    Use it for 'what is like this article' and to explain recommendations. Attributes only (no images). NOT for
    purchase-based similarity (bought-together lives in recommend_for_customer) and not for numbers. k is 1..50. Check
    `index_status` in the result."""
    return S.similar_articles(article_id, k)


# ------------------------------------------------------------------------------------------ CLI
def run_check() -> int:
    """Static + database + dbt consistency checks. Prints a PASS/WARN/FAIL list; returns the exit code."""
    import duckdb

    from . import registry as R
    from .definitions import Manifest
    from .env import load_settings

    results: list[tuple[str, str, str]] = []          # (status, name, detail)

    def add(report: R.Report, name: str) -> None:
        for e in report.errors:
            results.append(("FAIL", name, e))
        for w in report.warnings:
            results.append(("WARN", name, w))
        if report.ok:
            results.append(("PASS", name, ""))

    try:
        s = load_settings()
        load_errors: list[str] = []
        reg = R.load_registry(s.semantic_dir, load_errors)
        for e in load_errors:
            results.append(("FAIL", "load semantic YAML", e))
        detail = (f"domains={sorted(reg.specs)}, rules={len(reg.rules)}, glossary terms={len(reg.terms)}, "
                  f"question trees={len(reg.trees)}")
        results.append(("PASS" if not load_errors else "WARN", "load semantic YAML", detail))
    except Exception as exc:                        # noqa: BLE001
        print(f"[FAIL] load semantic YAML: {exc}")
        return 1
    manifest = Manifest.load(s.manifest_path) if s.manifest_path.is_file() else None
    conn = None
    try:
        conn = duckdb.connect(str(s.duckdb_path), read_only=True)
        results.append(("PASS", "open database read-only", str(s.duckdb_path)))
    except Exception as exc:                        # noqa: BLE001
        results.append(("FAIL", "open database read-only", f"{s.duckdb_path}: {exc}"))
    for spec in reg.specs.values():
        add(R.validate_spec(spec, reg), f"validate_spec [{spec.domain}]")
        if conn is not None:
            add(R.validate_db(spec, conn), f"validate_db [{spec.domain}]")
        add(R.validate_definitions(spec, manifest), f"depends_on definitions [{spec.domain}]")
        drafts = [m.id for m in spec.metrics.values() if m.status != "certified"]
        if drafts:
            results.append(("WARN", f"metric status [{spec.domain}]", f"not certified yet: {drafts}"))
    try:
        add(R.validate_rules_vs_vars(reg.rules, R.load_dbt_vars(s.dbt_project_path)), "business rules == dbt vars")
    except Exception as exc:                        # noqa: BLE001
        results.append(("FAIL", "business rules == dbt vars", str(exc)))
    for rule in reg.rules.values():
        if rule.confirmed is False:
            results.append(("WARN", "business rules", f"{rule.id} ({rule.name}) is assumed, not confirmed"))
    for status, name, detail in results:
        print(f"[{status}] {name}" + (f": {detail}" if detail else ""))
    fails = sum(1 for r in results if r[0] == "FAIL")
    print(f"{sum(r[0] == 'PASS' for r in results)} passed, {sum(r[0] == 'WARN' for r in results)} warnings, {fails} failed")
    return 1 if fails else 0


def _wire_prompts() -> list[str]:
    """Register one MCP prompt per `.claude/skills/analysis-*` skill (see prompts.py)."""
    from .prompts import register_prompts

    return register_prompts(mcp)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if "--list-tools" in argv:
        print("\n".join(TOOL_NAMES))
        return
    if "--check" in argv:
        sys.exit(run_check())
    _wire_prompts()
    mcp.run()


if __name__ == "__main__":
    main()
