---
title: "Customer cohort review: new and returning customers, 2020-08 versus 2020-07"
question: "Did the customer base renew itself in 2020-08 as in 2020-07: new customers, returning customers, repeat rate, and which segments moved?"
skill: analysis-customer-cohort-review
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-customer-cohort-review)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-07].metrics.new_customers"
    value: 134
  - id: E2
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-08].metrics.new_customers"
    value: 125
  - id: E3
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "total_change.pct"
    value: -6.72
    display: "-6.7%"
    tolerance: 0.05
  - id: E4
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-07].metrics.active_customers"
    value: 1913
  - id: E5
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-08].metrics.active_customers"
    value: 1949
  - id: E6
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-07].metrics.returning_customers"
    value: 1779
  - id: E7
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-08].metrics.returning_customers"
    value: 1824
  - id: E8
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-07].metrics.new_share"
    value: 0.07004705
    display: "7.0%"
    scale: 100
    tolerance: 0.0005
  - id: E9
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-08].metrics.new_share"
    value: 0.06413545
    display: "6.4%"
    scale: 100
    tolerance: 0.0005
  - id: E10
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-07].metrics.repeat_rate"
    value: 0.56403555
    display: "56.4%"
    scale: 100
    tolerance: 0.0005
  - id: E11
    tool: query_metrics
    args: {"metrics": ["new_customers", "active_customers", "returning_customers", "new_share", "repeat_rate"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "customer"}
    path: "data[period=2020-08].metrics.repeat_rate"
    value: 0.56644433
    display: "56.6%"
    scale: 100
    tolerance: 0.0005
  - id: E12
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=age_band].top_drivers[value=25-34].change"
    value: -12.0
  - id: E13
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=age_band].top_drivers[value=25-34].explains_pct"
    value: 133.33
    display: "133.3%"
    tolerance: 0.05
  - id: E14
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=age_band].top_drivers[value=45-54].change"
    value: 7.0
  - id: E15
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=age_band].top_drivers[value=45-54].explains_pct"
    value: -77.78
    display: "-77.8%"
    tolerance: 0.05
  - id: E16
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=club_member_status].top_drivers[value=ACTIVE].explains_pct"
    value: 100.0
    display: "100.0%"
    tolerance: 0.05
  - id: E17
    tool: analyze_rca
    args: {"metric": "new_customers", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "customer"}
    path: "branches[dimension=preferred_channel].top_drivers[value=store].explains_pct"
    value: 88.89
    display: "88.9%"
    tolerance: 0.05
  - id: E18
    tool: query_metrics
    args: {"metrics": ["active_customers", "new_customers", "repeat_rate"], "period_type": "month", "periods": ["2020-08"], "breakdown": "club_member_status", "domain": "customer"}
    path: "data[value=ACTIVE].metrics.new_customers"
    value: 115
  - id: E19
    tool: query_metrics
    args: {"metrics": ["active_customers", "new_customers", "repeat_rate"], "period_type": "month", "periods": ["2020-08"], "breakdown": "club_member_status", "domain": "customer"}
    path: "data[value=ACTIVE].metrics.repeat_rate"
    value: 0.56489842
    display: "56.5%"
    scale: 100
    tolerance: 0.0005
---

# Customer cohort review: new and returning customers, 2020-08 versus 2020-07

## Summary
- New customers (reportable first purchases, BR03) went from 134 [E1] in 2020-07 to 125 [E2] in 2020-08, a change of -6.7% [E3]. Active customers rose from 1913 [E4] to 1949 [E5], and returning customers from 1779 [E6] to 1824 [E7]: the base grew through returning buyers.
- New share of active customers went from 7.0% [E8] to 6.4% [E9]; the repeat rate (`repeat_rate`, BR10) went from 56.4% [E10] to 56.6% [E11].
- Question tree `why_new_customers_changed`: by age band, 25-34 changed by -12 [E12] customers (133.3% [E13] of the net change) and 45-54 by 7 [E14] (-77.8% [E15]). These shares exceed the whole change or go negative because bands move in opposite directions on a small net change; read them with the counts.
- By club status, ACTIVE members hold 100.0% [E16] of the net change, and by preferred channel the store-leaning group holds 88.9% [E17]; the ACTIVE group had 115 [E18] new customers in 2020-08 and a repeat rate of 56.5% [E19].
- Caveat: synthetic sample: validates tooling, not H&M facts.

## Evidence index
| id | what | tool |
|---|---|---|
| E1 to E11 | monthly customer KPIs and change | `query_metrics`, `analyze_rca` |
| E12 to E15 | age band drivers | `analyze_rca` |
| E16, E17 | club status and preferred channel drivers | `analyze_rca` |
| E18, E19 | the ACTIVE club segment | `query_metrics` |

## Drivers
1. Age band: the 25-34 band lost new customers while 45-54 gained some; the top driver is above the stop-rule share, but it is offset by another band.
2. Club status: almost all new customers are ACTIVE club members, so the club split barely separates anything.
3. Preferred channel (BR11): a static trait over the whole history; it describes the new customers, it does not time the change.
4. Hypothesis (not a finding): month-to-month noise on about 125 [E2] new customers is large; a single-month change is not yet a trend.

## Caveats
- Caveat: channel mapping (1 = Store, 2 = Online) is assumed and unconfirmed (BR05); state it whenever a channel is named. It affects `preferred_channel` and the omnichannel metrics.
- Before 2019-03 first purchases are not reported as new (BR03 warm-up); this review starts in 2020.
- Cohort retention curves (`gold.mart_customer_cohort`) have no MCP tool, so retention by cohort month is not in this report.
- No acquisition, campaign or web data; descriptive, not causal.
- Caveat: synthetic sample: validates tooling, not H&M facts.
- Data through 2020-09-22; both months are complete.

## Next questions
- Compare 2020-08 with 2019-08 to separate seasonality from a trend.
- A cohort-retention tool is needed for the heat map (ask `semantic-steward` and `app-engineer`).
- Is the `55+` band's repeat rate different from the average? Use `query_metrics(["repeat_rate"], "month", ["2020-08"], breakdown="age_band", domain="customer")`.
