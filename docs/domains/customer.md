# Domain: customer

Status: **built and certified on the synthetic sample** (14 metrics); not yet run on the real H&M data.
Owner: `semantic-steward`, `data-engineer`. Design: [design §6, §7](../design.md#6-domains--metrics). Aggregates only; the sample is synthetic.

## 1. Sources
`silver.transactions` (purchases), `silver.customers` (`age`, `club_member_status`, `fashion_news_frequency`), shared gold `dim_customer` (first and last purchase), `fact_visit`.

## 2. Definitions
- **Active** = a purchase in the period (BR02). **Rolling active (90d)** = a purchase in `(period_end - 90 days, period_end]`, independent of the period length.
- **New** = first purchase in the period and on or after 2019-03-01 (BR03). **New (unreported)** = first purchase in the period but before 2019-03-01 (warm-up, mostly existing customers). **Returning** = active with first purchase before the period start. On every row: new + unreported + returning = active.
- **Repeat** = at least 2 visits in the period (BR10); `repeat_rate` = repeat / active. **Lapsed** = bought by `period_end` but not in the last 180 days (BR09).
- **Omnichannel / store-only / online-only** = visits in both / one / the other channel in the period (BR05 assumed); they add up to active.
- **Preferred channel** = store-visit share over the whole history: > 0.6 store, < 0.4 online, 0.4-0.6 both (BR11, approved 2026-12-08). A static trait that looks ahead of earlier periods.
- **Cohort** = month of first purchase; retention = active_customers / cohort_size at query time (never summed over months).

## 3. Rules used
BR02, BR03, BR04, BR05, BR06, BR07, BR09, BR10, BR11.

## 4. Marts and semantic layer
| Mart | Grain |
|---|---|
| `mart_customer_period` | period catalogue |
| `mart_customer_metrics_period` | period x grid row; `breakdown` = `'(All)'` or one of age_band, club_member_status, fashion_news_frequency, preferred_channel |
| `mart_customer_metrics_daily` | day x the four dimensions; additive only (`new_customers`, `visits`, `sales`, `units`); **no channel** (a new customer can buy in both channels on day one) |
| `mart_customer_data_status` | one row per source |
| `mart_customer_cohort` (extra) | first-purchase month x months since first purchase: `cohort_size`, `active_customers`, `sales` |

Each customer has one value per dimension, so counts add up across the values of ONE dimension (`additive_across` in `semantic/customer/metrics.yml`) but never across periods. Metrics: 10 base + 4 ratios. Trees: `why_new_customers_changed`, `why_active_customers_changed`.

## 5. Reconciliation (what is tested, how)
`warehouse/dbt/tests/customer/`: `assert_customer_total_equals_base` (total rows equal a recompute from the base lines), `assert_customer_dimension_additivity`, `assert_customer_active_customers_non_additive`, `assert_customer_new_returning_identity`, `assert_customer_cohort_ties_out`, `assert_customer_metrics_period_grain`, `assert_customer_period_mart_has_every_period`, `assert_customer_data_status_freshness`, `assert_customer_preferred_channel` (BR11), and the rule tests `assert_br02_active_window`, `assert_br09_lapsed_window`, `assert_br10_repeat_rate` (each recomputed from silver for LTD, all months and the last 14 weeks only; longer coverage is too heavy at scale, and `assert_br09_lapsed_window` is the slowest test in the project).
Golden questions: `evals/customer/golden_questions.yml`, 52 questions (every metric x LTD, week, month, 4 dimensions, daily) with SQL on silver; rule values come in as placeholders from the dbt vars. Mutation proof: renaming the `repeat_customers` column in a temp copy makes 24 questions fail.

## 6. Exports and MCP tools
Same tools as sales through `domain: customer` (`query_metrics`, `query_daily`, `get_breakdown`, `get_trend`, `compare_periods`, `analyze_rca`, `explain_metric`). `analyze_rca` uses only the customer dimensions. `get_customer_profile` (Phase 5, aggregates only) is implemented.

## 7. Change log
| Date | Change | Why / effect |
|---|---|---|
| 2026-12-07 | Initial build: 4 marts + cohort table, 14 metrics, 12 tests (Phase 4 on the sample) | |
| 2026-12-07 | `new_customers_unreported` added | So that new + unreported + returning = active on every row (N39) |
| 2026-12-07 | `returning` = active with first purchase before the period start; `preferred_channel` over the whole history | Definitions fixed to build the marts (N39) |
| 2026-12-07 | Daily mart has no `sales_channel` | New customers would not add up across channels (N39) |
| 2026-12-07 | BR11 added as `proposed` with test `assert_customer_preferred_channel` | N42; the user has not approved it |
| 2026-12-08 | BR11 approved by the user (values unchanged: 0.4 / 0.6) | User decision |
| 2026-12-07 | BR02 / BR09 / BR10 tests written (were listed in the register but missing) | Alignment finding 7 |
| 2026-12-07 | All 14 metrics `certified` by golden questions | QA gate (N46) |
| 2026-12-07 | Open: club member values `ACTIVE / PRE-CREATE / LEFT CLUB` are assumed (N4); BR05 unconfirmed | Needs the real-data profile |
| 2026-12-07 | Phase 4-5 review fixes that reach this domain: `compare_periods` on ratio metrics (`repeat_rate`, `new_share`, ...) uses mix/rate; alerts refuse under a data scope; `get_customer_profile` is now implemented (aggregates only) | N61, N63, N67; no metric value changed |
| 2026-12-07 | Phase 6: playbook `new-customers-fell` and skill `analysis-customer-cohort-review` use this domain; no cohort-retention tool exists yet, so the cohort review cannot show retention by cohort (open, docs/design.md §18) | N78 |
