---
playbook: new-customers-fell
question_tree: why_new_customers_changed
skill: analysis-customer-cohort-review
metrics: [new_customers, new_customers_unreported, returning_customers, active_customers, new_share, repeat_rate]
---
# Playbook: new customers fell

Use when the number of customers buying for the first time looks lower than before. Question tree: `why_new_customers_changed`. Skill: `analysis-customer-cohort-review`.

## Trigger
- `new_customers` for a month or week is lower than the previous period or the same month last year.
- A request such as "are we acquiring fewer customers?".

## First checks
1. Period start: `new_customers` is reported only from 2019-03-01 (`BR03`). Earlier firsts are `new_customers_unreported`. Do not compare across that edge.
2. `query_metrics(["new_customers","new_customers_unreported","returning_customers","active_customers","new_share"], "month", [p1, p2], domain="customer")`: check the identity new + unreported + returning = `active_customers` on each row.
3. `get_data_status("customer")`: freshness and partial period (`BR06`).
4. `analyze_rca("new_customers", "month", p1, p2, domain="customer")`.
5. `query_metrics(["repeat_rate","returning_share"], ...)`: separate "fewer new" from "fewer returning".

## The question tree to follow
`why_new_customers_changed`: no KPI decomposition; branches `age_band`, `club_member_status`, `preferred_channel`. Stop at 80% or depth 3.

## How to read the result
- `new_customers` is additive: it adds up across days, weeks and the values of one dimension (a customer is new once). A segment's contribution is its change divided by the total change.
- With small counts, one segment can explain more than 100% of a small net change because others offset it (for example one band down 12, another up 7). Report the counts alongside the share.
- A fall in `new_customers` while `active_customers` rises means the base grew through returning buyers: check `new_share` and `returning_share` (ratios, never summed).
- `preferred_channel` (`BR11`) is a static trait over the whole history, so it looks ahead of the period. Use it as a description, not as an "as of" fact.

## Typical causes in fashion retail (hypotheses, not facts)
- Fewer acquisition campaigns or a smaller launch event (no campaign data in this platform).
- Seasonal first purchases (back-to-school, holidays) shifting between months.
- Hypothesis: fewer store visits cutting walk-in acquisition, if the fall sits in store-leaning customers (no store-operations data here to test it).
- A club or loyalty change that moved who is registered.

## What NOT to conclude
- Before 2019-03 "new" is mostly existing customers (data starts 2018-09-20, warm-up `BR03`).
- No acquisition source, marketing, traffic or session data: acquisition drivers cannot be tested.
- `preferred_channel` and channel splits depend on `BR05` (assumed); say so.
- No causal claim; no regional view; no cohort retention beyond what `query_metrics` returns (the cohort mart has no tool).

## Next actions
- Report counts, percent change and the top segment, with `data_through`.
- Compare the same month a year earlier before calling it a trend (seasonality).
- If `repeat_rate` also fell, hand over to CRM for retention analysis.
- Propose a metric to `semantic-steward` if a cohort retention tool is needed.
