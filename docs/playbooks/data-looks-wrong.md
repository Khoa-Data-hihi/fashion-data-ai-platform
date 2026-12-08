---
playbook: data-looks-wrong
question_tree: none
skill: analysis-data-health
metrics: [sales, units, active_customers]
---
# Playbook: the data looks wrong

Use before explaining any surprising number: first rule out a data problem. Skill: `analysis-data-health`. No question tree applies; the checks below are the tree.

## Trigger
- A number is implausible (zero, a spike, a drop of 30% or more in one week).
- A dashboard disagrees with a tool answer, or two analysts report different totals.
- An alert `A1` (data age), `A2` (dbt failures) or `A8` (daily outlier) fired.

## First checks
1. `get_data_status(domain)` for `sales`, `customer`, `product`, `reco`: `data_through`, row counts per source, gold table counts equal source counts.
2. `list_alerts()`: read `rules` for `A1`, `A2`, `A5`, `A8`, `A9`, `A10` (status ok or not, and the number of dbt nodes by status).
3. `list_periods(domain, "week")`: is the period partial (`is_partial`)? The frozen clock means "today" is 2020-09-22 (`BR06`).
4. `get_business_rules()`: which rules are `confirmed: false`? `BR05` is assumed.
5. `explain_metric(metric)` and `describe_column(table, column)`: is the definition what the reader thinks (for example gross `sales`, not net, `BR01`)?
6. Reconcile: `query_metrics` total versus `get_breakdown` total versus `compare_periods` total of the same period; they must agree.

## How to read the result
- Row counts: gold row count equal to the source count means nothing was dropped or deduplicated. Identical transaction rows are real units.
- `A2` counts dbt nodes: any failed test node means the numbers may be stale or wrong until fixed.
- A drop that appears in `sales`, `units`, `visits` and `active_customers` together is a real volume movement or a missing load; a drop in one only suggests a definition or mapping issue.
- Totals are never rebuilt by summing breakdown rows: distinct counts (`active_customers`, `visits`) do not add up across periods; the `(All)` total is computed.

## Typical causes (hypotheses, not facts)
- Partial last period (week or month still running).
- Late or missing load of the newest days.
- A period label typed in a different grain (week versus month).
- A definition difference: active window (`BR02`), visit (`BR04`), new-customer start (`BR03`), ISO week (`BR06`).
- A mapping assumption (`BR05`) that is wrong, which flips channel stories.

## What NOT to conclude
- Do not call a data movement an error only because it is large: check where it sits first (`analyze_rca`, channel split). Hypothesis, not a finding: if the real data shows a large drop of one channel exactly when the other rises, that supports the `BR05` mapping (1 = Store, 2 = Online) rather than a data error; check with the BR05 SQL in `docs/data-discovery.md`.
- Do not fix numbers by hand or dedupe rows. Do not guess a value the tools do not return.
- No net sales (`BR01`), no web data, no causal claim.
- On the synthetic sample, results validate tooling only.

## Next actions
- Write the checklist result as a draft report (`analysis-data-health`).
- If a source is stale or a dbt node failed, send it to `data-engineer`; if a definition is unclear, to `semantic-steward`.
- If everything passes, return to the business playbook (`sales-dropped.md`) and explain the move.
- Do not run `dbt build` while another process reads the warehouse (single writer).
