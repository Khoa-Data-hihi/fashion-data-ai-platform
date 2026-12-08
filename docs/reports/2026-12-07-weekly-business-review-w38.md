---
title: "Weekly business review: 2020-W38 versus 2020-W37"
question: "What happened to the business in the latest complete week (2020-W38) compared with the week before, and which alerts are open?"
skill: analysis-weekly-business-review
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-weekly-business-review)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W37].metrics.sales"
    value: 78.1012
    display: "78.1"
    tolerance: 0.05
  - id: E2
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W38].metrics.sales"
    value: 72.9709
    display: "73.0"
    tolerance: 0.05
  - id: E3
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "dim": "sales_channel", "domain": "sales"}
    path: "total.pct_change"
    value: -6.57
    display: "-6.6%"
    tolerance: 0.05
  - id: E4
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W37].metrics.units"
    value: 2464
  - id: E5
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W38].metrics.units"
    value: 2298
  - id: E6
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W37].metrics.active_customers"
    value: 824
  - id: E7
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W38].metrics.active_customers"
    value: 813
  - id: E8
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W37].metrics.online_share"
    value: 0.32192445
    display: "32.2%"
    scale: 100
    tolerance: 0.0005
  - id: E9
    tool: query_metrics
    args: {"metrics": ["sales", "units", "active_customers", "online_share", "avg_item_price"], "period_type": "week", "periods": ["2020-W37", "2020-W38"]}
    path: "data[period=2020-W38].metrics.online_share"
    value: 0.30763087
    display: "30.8%"
    scale: 100
    tolerance: 0.0005
  - id: E10
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "dim": "sales_channel", "domain": "sales"}
    path: "data[value=Online].pct_change"
    value: -10.72
    display: "-10.7%"
    tolerance: 0.05
  - id: E11
    tool: compare_periods
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "dim": "sales_channel", "domain": "sales"}
    path: "data[value=Store].pct_change"
    value: -4.6
    display: "-4.6%"
  - id: E12
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "domain": "sales"}
    path: "kpi_split.drivers[driver=items_per_visit].explains_pct"
    value: 83.71
    display: "83.7%"
    tolerance: 0.05
  - id: E13
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "domain": "sales"}
    path: "kpi_split.drivers[driver=items_per_visit].pct_change"
    value: -5.53
    display: "-5.5%"
    tolerance: 0.05
  - id: E14
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "domain": "sales"}
    path: "kpi_split.drivers[driver=active_customers].explains_pct"
    value: 19.78
    display: "19.8%"
    tolerance: 0.05
  - id: E15
    tool: analyze_rca
    args: {"metric": "sales", "period_type": "week", "p1": "2020-W37", "p2": "2020-W38", "domain": "sales"}
    path: "branches[dimension=sales_channel].top_drivers[value=Online].explains_pct"
    value: 52.52
    display: "52.5%"
    tolerance: 0.05
  - id: E16
    tool: list_alerts
    args: {"lookback_weeks": 8}
    path: "alerts[rule=A9].evidence.prev_share_pct"
    value: 28.84
    display: "28.8%"
    tolerance: 0.05
  - id: E17
    tool: list_alerts
    args: {"lookback_weeks": 8}
    path: "alerts[rule=A9].evidence.share_pct"
    value: 34.98
    display: "35.0%"
    tolerance: 0.05
  - id: E18
    tool: list_alerts
    args: {"lookback_weeks": 8}
    path: "alerts[rule=A9].evidence.change_pp"
    value: 6.14
    display: "6.1"
    tolerance: 0.05
---

# Weekly business review: 2020-W38 versus 2020-W37

## Summary
- Gross sales (price index) were 73.0 [E2] in 2020-W38 against 78.1 [E1] in 2020-W37, a change of -6.6% [E3]. Units went from 2464 [E4] to 2298 [E5]; active customers from 824 [E6] to 813 [E7].
- The week of 2020-09-21 onward (2020-W39) is partial at `data_through` and is left out on purpose.
- Online share of sales was 30.8% [E9] against 32.2% [E8]. By channel, sales in the Online channel changed -10.7% [E10] and in the Store channel -4.6% [E11].
- Top driver (question tree `why_sales_changed`): the KPI split attributes 83.7% [E12] of the net change to items per visit (it changed -5.5% [E13]), while active customers carry 19.8% [E14]. The channel branch is balanced: Online explains 52.5% [E15]. Items per visit meets the stop rule, so the drivers are basket size, not buyer count.
- Open alert: `A9` flagged the Online channel's weekly share, from 28.8% [E16] to 35.0% [E17] between 2020-W34 and 2020-W35 (a move of 6.1 pp [E18]); it is inside the look-back window of the alert tool and no `A5` weekly-drop alert is open.
- Caveat: synthetic sample: validates tooling, not H&M facts.

## Evidence index
| id | what | tool |
|---|---|---|
| E1 to E11 | KPI tiles for both weeks and channel changes | `query_metrics`, `compare_periods` |
| E12 to E15 | KPI split and channel contribution | `analyze_rca` |
| E16 to E18 | the online-share alert | `list_alerts` |

## KPI tiles
| KPI | 2020-W37 | 2020-W38 |
|---|---|---|
| `sales` (price index) | 78.1 [E1] | 73.0 [E2] |
| `units` | 2464 [E4] | 2298 [E5] |
| `active_customers` | 824 [E6] | 813 [E7] |
| `online_share` | 32.2% [E8] | 30.8% [E9] |

## Drivers
1. KPI split (exact): `items_per_visit` is the main factor; `avg_item_price` and `visits_per_customer` are close to flat.
2. Channel: both channels fell and their shares of the net change are close to an even split, so no single channel explains it.
3. Hypothesis (not a finding): smaller baskets after a strong week can be a plain reversion; the data cannot test it.

## Caveats
- Caveat: channel mapping (1 = Store, 2 = Online) is assumed and unconfirmed (BR05); state it whenever a channel is named.
- Caveat: sales are gross, in price index, not currency; net sales do not exist (BR01).
- `items_per_visit` is approximate because a visit is customer x day x channel (BR04): there is no basket id.
- No web or session data; descriptive attribution, not causal.
- Caveat: synthetic sample: validates tooling, not H&M facts.
- Data through 2020-09-22.

## Next questions
- Is the 2020-W35 online-share jump a single-week event? Run `analyze_rca("online_share", "week", "2020-W34", "2020-W35")` (playbook `online-share-jumped`).
- Does the smaller basket show in a single `index_group` or `garment_group`? Continue the tree.
