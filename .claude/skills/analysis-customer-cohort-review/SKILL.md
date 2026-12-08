---
name: analysis-customer-cohort-review
description: "Reviews the customer base for a month or week: new, returning and active customers, new share, repeat rate, and which age band, club status or preferred channel drove a change in new customers (question tree why_new_customers_changed). Use it when someone asks whether acquisition or retention is changing, 'are we losing customers?', or before a CRM or loyalty discussion."
---
# Customer cohort review

Playbook: `docs/playbooks/new-customers-fell.md`. Question tree: `why_new_customers_changed`. Domain: `customer`. Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- period_type: `month` (default) or `week`
- p1: base period label, for example `2020-07`
- p2: comparison period label, for example `2020-08`
- segment: optional dimension to profile, one of `age_band`, `club_member_status`, `preferred_channel`
- slug: optional short name for the report file

## Steps
1. `get_data_status(domain="customer")`: note `data_through`.
2. `list_periods(domain="customer", period_type=<period_type>)`: both labels exist, not partial, and not before 2019-03 (BR03: earlier firsts are not reported as new).
3. `get_question_tree(id="why_new_customers_changed")`.
4. `query_metrics(metrics=["new_customers","active_customers","returning_customers","new_share","repeat_rate"], period_type, periods=[p1, p2], domain="customer")`: check new + `new_customers_unreported` + returning = active on each row.
5. `analyze_rca(metric="new_customers", period_type, p1, p2, domain="customer")`: contributions by `age_band`, `club_member_status`, `preferred_channel`; stop at the stop rule or depth 3.
6. `query_metrics(metrics=["active_customers","new_customers","repeat_rate"], period_type, periods=[p2], breakdown=<segment>, domain="customer")`: profile one segment; its rows add up to the `(All)` row for counts, never for ratios.
7. Cohort retention (`gold.mart_customer_cohort`) has no MCP tool: state this gap instead of estimating retention.
8. Write the memo with counts next to every share.

## Checks
- Totals reconcile: segment counts sum to the `(All)` row for additive counts only; ratios (`new_share`, `repeat_rate`) are read per row, never summed. WHY: ratios do not add.
- `data_through` cited; periods complete. WHY: partial months bias counts.
- BR03 warm-up respected: no "new" statement before 2019-03. WHY: earlier firsts are mostly existing customers.
- BR05 caveat carried when `preferred_channel` or omnichannel metrics appear; `preferred_channel` (BR11) is a whole-history trait. WHY: it is assumed and looks ahead of the period.
- Small counts: report the count beside each share; shares above the whole change are offsets. WHY: avoid over-reading noise.
- No acquisition-source or causal claim. WHY: no campaign or web data exist.
- Every number has an evidence id. WHY: pre-check.

## Report
Write `docs/reports/<date>-customer-cohort-review-<slug>.md` (for example `docs/reports/2026-12-07-customer-cohort-review-2020-08.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-customer-cohort-review
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-customer-cohort-review)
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
Inputs: `period_type=month`, `p1=2020-07`, `p2=2020-08`, `segment=club_member_status`. Report: `docs/reports/2026-12-07-customer-cohort-review-2020-08.md`.
| Number | Tool | Path | Expected |
|---|---|---|---|
| New customers 2020-08 | `query_metrics` | `data[period=2020-08].metrics.new_customers` | 125 |
| Change of new customers | `analyze_rca` | `total_change.pct` | -6.72 |
| Age band 25-34 explains | `analyze_rca` | `branches[dimension=age_band].top_drivers[value=25-34].explains_pct` | 133.33 |
| Repeat rate 2020-08 | `query_metrics` | `data[period=2020-08].metrics.repeat_rate` | 0.56644433 |
| Active club members, new | `query_metrics` | `data[value=ACTIVE].metrics.new_customers` | 115 |
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
