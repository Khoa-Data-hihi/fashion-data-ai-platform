---
name: analysis-weekly-business-review
description: "Produces the weekly business memo: KPI tiles for the latest complete week against the week before, the open alerts (A5, A8, A9, A10), and the top driver of the biggest move. Use it every Monday, before any leadership update, or when someone asks 'how did last week go?' or 'what changed this week?'; start here before diving into a single metric."
---
# Weekly business review

Playbooks: `docs/playbooks/sales-dropped.md`, `docs/playbooks/online-share-jumped.md`, `docs/playbooks/data-looks-wrong.md`. Question tree for the top driver: `why_sales_changed`. Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- week: the week under review as ISO week, default the latest complete week before `data_through` (for example `2020-W38`)
- compare_with: the week to compare with, default the previous ISO week (for example `2020-W37`)
- lookback_weeks: optional, window of the alert scan, default 8
- slug: optional short name for the report file

## Steps
1. `get_data_status(domain="sales")`: note `data_through`.
2. `list_periods(domain="sales", period_type="week")`: pick the latest week with `is_partial` false; leave the running week out and say so. WHY: a partial week fakes a fall.
3. `query_metrics(metrics=["sales","units","active_customers","online_share","avg_item_price"], period_type="week", periods=[compare_with, week])`: the KPI tiles; read the `(All)` rows.
4. `compare_periods(metric="sales", period_type="week", p1=compare_with, p2=week, dim="sales_channel")`: percent change of `sales` and channel changes.
5. `analyze_rca(metric="sales", period_type="week", p1=compare_with, p2=week)`: top driver from `kpi_split` and the channel branch; follow `why_sales_changed` only as far as the stop rule.
6. `list_alerts(lookback_weeks=<lookback_weeks>)`: list open alerts by rule and week (`A5` drops, `A8` outliers, `A9` online-share shifts with RCA causes, `A10` reco quality); cite the alert id and its `evidence`.
7. If `online_share` moved by many points (alert `A9`), call `analyze_rca(metric="online_share", ...)` for that week pair (mix versus rate), see the online-share playbook.
8. Write the memo: tiles, top driver, open alerts, one next action per alert.

## Checks
- Totals reconcile: tiles are the `(All)` rows; channel rows are never summed into them. WHY: distinct counts do not add up.
- `data_through` cited; the running week is excluded and named. WHY: freshness and partial-period bias.
- Only certified metrics. WHY: tiles must match the semantic layer.
- BR05 caveat carried (channel and `online_share` numbers); BR01 stated. WHY: both change how a number is read.
- Ratio moves are quoted in percentage points, not percent of percent. WHY: 28.8% to 35.0% is 6.1 points.
- Alerts quoted with id and week, never paraphrased into causes the tool did not give. WHY: alert causes are tool output, not opinion.
- No number without an evidence id. WHY: pre-check.

## Report
Write `docs/reports/<date>-weekly-business-review-<slug>.md` (for example `docs/reports/2026-12-07-weekly-business-review-w38.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-weekly-business-review
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-weekly-business-review)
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
Inputs: `week=2020-W38`, `compare_with=2020-W37`, `lookback_weeks=8`. Report: `docs/reports/2026-12-07-weekly-business-review-w38.md`.
| Number | Tool | Path | Expected |
|---|---|---|---|
| Sales W38 | `query_metrics` | `data[period=2020-W38].metrics.sales` | 72.9709 |
| Change of sales | `compare_periods` | `total.pct_change` | -6.57 |
| Online share W38 | `query_metrics` | `data[period=2020-W38].metrics.online_share` | 0.30763087 |
| Items per visit share of the change | `analyze_rca` | `kpi_split.drivers[driver=items_per_visit].explains_pct` | 83.71 |
| Online-share alert move | `list_alerts` | `alerts[rule=A9].evidence.change_pp` | 6.14 |
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
