---
title: "Why did sales fall between 2020-W10 and 2020-W14?"
question: "Why did sales fall between 2020-W10 and 2020-W14?"
skill: analysis-why-sales-changed
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-why-sales-changed)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "total_change.p1"
    value: 80.7016507
    display: "80.7"
    tolerance: 0.05
  - id: E2
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "total_change.p2"
    value: 50.6620088
    display: "50.7"
    tolerance: 0.05
  - id: E3
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "total_change.pct"
    value: -37.22
    display: "-37.2%"
    tolerance: 0.05
  - id: E4
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "dim": "sales_channel", "domain": "sales"}
    path: "total.pct_change"
    value: -37.22
    display: "-37.2%"
    tolerance: 0.05
  - id: E5
    tool: get_breakdown
    args: {"metric": "sales", "period_type": "week", "period": "2020-W14", "dims": ["sales_channel"], "domain": "sales"}
    path: "total"
    value: 50.6620088
    display: "50.7"
    tolerance: 0.05
  - id: E6
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "branches[dimension=sales_channel].top_drivers[value=Store].explains_pct"
    value: 115.3
    display: "115.3%"
    tolerance: 0.05
  - id: E7
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "branches[dimension=sales_channel].top_drivers[value=Online].explains_pct"
    value: -15.3
    display: "-15.3%"
    tolerance: 0.05
  - id: E8
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "dim": "sales_channel", "domain": "sales"}
    path: "data[value=Store].pct_change"
    value: -60.46
    display: "-60.5%"
    tolerance: 0.05
  - id: E9
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "dim": "sales_channel", "domain": "sales"}
    path: "data[value=Online].pct_change"
    value: 19.63
    display: "19.6%"
    tolerance: 0.05
  - id: E10
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "kpi_split.drivers[driver=active_customers].explains_pct"
    value: 53.23
    display: "53.2%"
    tolerance: 0.05
  - id: E11
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "kpi_split.drivers[driver=visits_per_customer].explains_pct"
    value: 26.74
    display: "26.7%"
    tolerance: 0.05
  - id: E12
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "kpi_split.drivers[driver=avg_item_price].explains_pct"
    value: 13.2
    display: "13.2%"
    tolerance: 0.05
  - id: E13
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "kpi_split.drivers[driver=items_per_visit].explains_pct"
    value: 6.83
    display: "6.8%"
    tolerance: 0.05
  - id: E14
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "kpi_split.drivers[driver=active_customers].pct_change"
    value: -21.95
    display: "-21.9%"
    tolerance: 0.05
  - id: E15
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W10", "p2": "2020-W14", "domain": "sales"}
    path: "branches[dimension=index_group].top_drivers[value=Ladieswear].explains_pct"
    value: 48.56
    display: "48.6%"
    tolerance: 0.05
---

# Why did sales fall between 2020-W10 and 2020-W14?

## Summary
- Gross sales (price index) went from 80.7 [E1] in 2020-W10 to 50.7 [E2] in 2020-W14, a change of -37.2% [E3] (`compare_periods` agrees: -37.2% [E4]).
- By channel (question tree `why_sales_changed`, first branch): Store explains 115.3% [E6] of the net change and Online -15.3% [E7], so Online partly offset the fall. in the Store channel sales changed -60.5% [E8], in the Online channel 19.6% [E9].
- KPI split (exact, signed shares of the change): active customers 53.2% [E10], visits per customer 26.7% [E11], average item price 13.2% [E12], items per visit 6.8% [E13]. Fewer buyers (active customers changed -21.9% [E14]) is the largest factor.
- Inside the total, the largest index group is Ladieswear with 48.6% [E15] of the net change; the channel branch already meets the stop rule, so deeper branches are context only.
- Caveat: synthetic sample: validates tooling, not H&M facts.

## Evidence index
| id | what | tool |
|---|---|---|
| E1, E2 | sales in both weeks | `analyze_rca` |
| E3, E4 | change of the total (both tools) | `analyze_rca`, `compare_periods` |
| E5 | total read back from the breakdown of the later week | `get_breakdown` |
| E6 to E9 | channel contributions and channel changes | `analyze_rca`, `compare_periods` |
| E10 to E14 | KPI split | `analyze_rca` |
| E15 | index group context | `analyze_rca` |

## Drivers
1. Total: p1 and p2 above; the later week total read from `get_breakdown` is 50.7 [E5], the same as the `analyze_rca` value for 2020-W14.
2. Channel: Store explains more than the whole net change because Online moved the other way (shares can exceed the whole change when segments offset).
3. KPI factors: the multiplicative identity is `sales` = `active_customers` x `visits_per_customer` x `items_per_visit` x `avg_item_price`.
4. Hypothesis (not a finding): a fall confined to store sales would produce this pattern, but its cause is not in the data; the data only shows where the change sits.

## Caveats
- Caveat: channel mapping (1 = Store, 2 = Online) is assumed and unconfirmed (BR05); state it whenever a channel is named.
- Caveat: sales are gross, in price index, not currency; net sales do not exist (BR01).
- No web, session or campaign data; descriptive attribution, not causal.
- Caveat: synthetic sample: validates tooling, not H&M facts.
- Data through 2020-09-22; both weeks are complete (not partial).

## Next questions
- Does `online_share` for the same weeks move in the same direction (`analyze_rca("online_share", ...)`)?
- Which garment groups drive the Ladieswear fall (next branch of the tree)?
- Is the same drop visible in the alert list (`list_alerts("2020-04-05")`, rule `A5`)?
