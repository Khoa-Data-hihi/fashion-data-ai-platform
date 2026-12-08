---
name: analysis-data-health
description: "Runs the data-health checklist: freshness (data_through versus the frozen clock), row counts from source to gold, dbt test results, open alerts, unconfirmed business rules, and reconciliation of totals across tools. Use it before trusting a surprising number, at the start of every analysis day, after any load or dbt run, or whenever two numbers disagree."
---
# Data health check

Playbook: `docs/playbooks/data-looks-wrong.md`. No question tree applies; the checklist is the tree. Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- as_of: optional date for the alert scan, default the frozen clock (`as_of_date`)
- domains: optional, default `sales`, `customer`, `product`, `reco`
- metric: optional metric to reconcile, default `sales`
- slug: optional short name for the report file

## Before you start
The dbt numbers come from `run_results.json` of the **last dbt command**. Run a full
`dbt build` first (not a `-s` selection), or the node counts will not be reproducible.

## Steps
1. `get_data_status(domain=<d>)` for each domain: `data_through`, `row_count` and `gold_row_count` per source, metric status counts.
2. `list_alerts(as_of=<as_of>)`: read `rules` for `A1` (data age), `A2` (dbt nodes by status), `A5`, `A8`, `A9`, `A10`; list every alert that is not info.
3. `get_business_rules()`: list rules with `confirmed: false` (BR05); `get_business_rules("mapping")` for the channel mapping.
4. `list_periods(domain="sales", period_type="week")`: the last periods and their `is_partial` flags.
5. Reconcile: `query_metrics(metrics=[<metric>,"units"], period_type="ltd", domain="sales")` against `get_breakdown(metric, period_type="ltd", period="LTD", dims=["sales_channel"])` `total`; the two must agree within rounding.
6. Spot-check a definition: `explain_metric(metric)` and `describe_table("silver.transactions")` (columns have definitions); full coverage is checked by `scripts/check_definitions.py`, not by a tool.
7. Fill the checklist table (check, result, source) and write the memo; route failures: stale or failed dbt node to `data-engineer`, unclear definition to `semantic-steward`.

## Checks
- Totals reconcile across `query_metrics`, `get_breakdown` and `compare_periods`; never rebuilt by summing breakdown rows. WHY: a mismatch means a definition or load problem.
- `data_through` cited for every domain and compared with `as_of_date`. WHY: the clock is frozen, so age is measured against it.
- Gold row counts equal source counts; identical transaction rows are not deduplicated. WHY: they are real units.
- BR05 listed as assumed and unconfirmed. WHY: it flips every channel story.
- Failed dbt nodes block conclusions: say "numbers may be wrong until fixed". WHY: tests guard the definitions.
- Reco timestamps are run times, not data dates. WHY: avoid a false stale alert.
- Every number has an evidence id; no estimate of a missing number. WHY: pre-check.

## Report
Write `docs/reports/<date>-data-health-<slug>.md` (for example `docs/reports/2026-12-07-data-health-2020-09-22.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-data-health
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-data-health)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: <fdp_mcp tool name>
    args: {<the exact arguments>}
    path: "<a.b[key=value].c>"
    value: <number as returned>
    display: "<as shown in the text>"   # or scale: 100
    tolerance: <optional, absolute, at most max(1e-6, 1% of |value|)>
---
# <title>
## Summary          3-5 bullets, each number followed by [E<n>]; last bullet: the synthetic-sample caveat when it applies
## Evidence index   table: id range, what, tool (no numbers)
## Drivers          numbered, hypotheses labelled "hypothesis, not a finding"
## Caveats          BR05 assumed, BR01 gross price index, no web data, descriptive not causal, data_through
## Next questions   2-4 follow-ups, each naming a tool or playbook
```

## Golden run
Inputs: `as_of` default, all four domains, `metric=sales`. Report: `docs/reports/2026-12-07-data-health-2020-09-22.md`.
| Number | Tool | Path | Expected |
|---|---|---|---|
| Transaction rows (source) | `get_data_status` | `data[source=transactions].row_count` | 195349 |
| Transaction rows (gold) | `get_data_status` | `data[source=transactions].gold_row_count` | 195349 |
| dbt nodes scanned | `list_alerts` | `rules.A2.nodes` | 336 |
| Lifetime sales | `query_metrics` (ltd) | `data[0].metrics.sales` | 6437.6248 |
| Breakdown total, lifetime sales | `get_breakdown` | `total` | 6437.62481853 |
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
