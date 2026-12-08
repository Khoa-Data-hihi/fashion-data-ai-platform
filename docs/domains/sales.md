# Domain: sales

Status: **built and certified on the synthetic sample** (13 metrics); not yet run on the real H&M data.
Owner: `semantic-steward` (definitions, change log), `data-engineer` (marts). Design: [design §6, §7](../design.md#6-domains--metrics).
Numbers here are aggregates from the sample, quoted from `logs/runs/*` and `docs/data-discovery.md`; the sample is synthetic, so they prove the tooling, not H&M facts.

## 1. Sources
| Source | Silver table | Grain | Used for |
|---|---|---|---|
| `transactions_train.csv` | `silver.transactions` | one row per unit sold (identical rows are real units, never deduplicated) | all measures |
| `articles.csv` | `silver.articles` | one row per article | product dimensions |
| `customers.csv` | `silver.customers` | one row per customer | `age_band`, `club_member_status` |
| seeds `ref_sales_channel`, `ref_age_band`, `ref_index_group_order` | `silver` seeds | lookup | channel names (BR05), age bands (BR07), ordering |

Gold: `dim_customer`, `dim_article`, `dim_date`, `fact_sales_line` (one row per unit, flags not filters), `fact_visit` (customer x day x channel, BR04).

## 2. Definitions
- **Sales** = sum of the scaled `price`: a **price index**, never currency; gross only, no net sales (BR01).
- **Units** = transaction rows. **Lines** = rows (daily mart only).
- **Visit** = one customer on one day in one channel (BR04); no basket or receipt id exists.
- **Active customers** = distinct customers with at least one purchase in the period (BR02, period flavour).
- **Online / store sales** and **online / store share** depend on the assumed channel mapping (BR05, `confirmed: false`).
- **Ratios** (`avg_item_price`, `items_per_visit`, `visits_per_customer`, `sales_per_customer`, `online_share`, `store_share`) are computed at query time from the base columns of the same row; never averaged. KPI tree: Sales = active customers x visits per customer x items per visit x avg item price.
- Weeks are ISO weeks (BR06); `is_partial` flags incomplete periods, also periods that start before the data (2018-W38, 2018-09).
- Unit price business name is "Unit price (scaled index)"; sums are "Sales (price index)".

## 3. Rules used
BR01 (gross sales), BR02 (active), BR04 (visit), BR05 (channel mapping, assumed), BR06 (ISO week), BR07 (age bands), BR03 only through `new_customers` in the customer domain. Values live in `semantic/business_rules.yml` and reach SQL through dbt vars.

## 4. Marts and semantic layer
| Mart | Grain |
|---|---|
| `mart_sales_period` | period catalogue (LTD, ISO weeks, months) |
| `mart_sales_metrics_period` | period x grid row; `breakdown` = `'(All)'` (the one total row, computed from the base lines) or one of 8 dimensions (index_group, product_group, garment_group, department, colour_group, sales_channel, age_band, club_member_status); the catalogue is left-joined so every period has a total row |
| `mart_sales_metrics_daily` | day x sales_channel x index_group x garment_group x age_band x club_member_status; additive only (`sales`, `units`, `lines`); no `'(All)'` rows |
| `mart_sales_data_status` | one row per source table; `latest_at` = `max(t_dat)`, plus `as_of_date`, `gold_table`, `gold_row_count` |

Semantic file: `semantic/sales/metrics.yml` (8 dimensions, 13 metrics; `period_notes` explain how to query). Visits add up across weeks, months and the visit-level dimensions (channel, age band, club status) but not across product dimensions; active customers never add up. Trees: `why_sales_changed`, `why_online_share_changed`, `why_active_customers_changed`.

## 5. Reconciliation (what is tested, how)
| Test (dbt, `warehouse/dbt/tests/sales/`) | Proves |
|---|---|
| `assert_sales_reconciles_to_silver` | rows and `SUM(price)` in `fact_sales_line` equal silver (sample: 195,349 rows, equal price sums); mutation proof: a price filter makes it fail |
| `assert_sales_mart_ties_to_fact_visit`, `assert_sales_period_totals_additive`, `assert_sales_dimension_additivity` | the marts tie to the visit fact; additive measures add up across periods and dimension values |
| `assert_sales_active_customers_non_additive` | the total row is not the sum of the breakdown rows |
| `assert_sales_channel_split`, `assert_br05_channel_mapping` | online + store = sales; unmapped channel ids are `(unknown)`, never store (mutation proof: `is_store` forced false makes the split test fail) |
| `assert_sales_metrics_period_grain`, `assert_sales_period_mart_has_every_period`, `assert_sales_data_status_freshness` | one row per grain key; every period has a total row; `latest_at` <= `as_of_date` |
| `assert_br01`, `br03` (two), `br04`, `br06`, `br07`, `br08` | rule values and definitions (see the business-rules register) |

Golden questions (`evals/sales/golden_questions.yml`, 89 questions): expected values are SQL over **silver**, independent of the marts; every metric has at least 7. Mutation proof: pointing `units` at the `visits` column in a temp copy of the semantic layer makes 22 questions fail.

## 6. Exports and MCP tools
`list_metrics`, `list_periods`, `query_metrics` (one dimension via `breakdown`), `query_daily` (combinations, additive only), `get_breakdown`, `get_trend`, `compare_periods`, `analyze_rca` (KPI split by LMDI, channel and hierarchy drill-down), `get_question_tree`, `explain_metric`, `get_data_status`, `list_alerts` (A1, A2, A5, A8, A9; A10 reads the reco domain). Results carry `data_through`, metric status and the BR05 caveat for channel results.

## 7. Change log
| Date | Change | Why / effect |
|---|---|---|
| 2026-12-07 | Initial build: silver, gold, 4 sales marts, 13 metrics (draft), rules BR01-BR10 | Phase 2-3 on the synthetic sample |
| 2026-12-07 | `breakdown` column added to `mart_sales_metrics_period` (decision N13) | Needed by the `mart_has_total_row` contract test; tools filter on it |
| 2026-12-07 | `data_status.latest_at` = `max(t_dat)` (was the frozen clock); extra columns `as_of_date`, `gold_table`, `gold_row_count` | True freshness (N21) |
| 2026-12-07 | Business name of `price` = "Unit price (scaled index)" | "Price index" for a unit price misled (N21) |
| 2026-12-07 | `is_online` / `is_store` explicit; unmapped channel ids become `(unknown)` | An unmapped id would have counted as store sales (N22) |
| 2026-12-07 | BR03 wording: "about 5.5-6 months, reporting from 2019-03-01" (value unchanged) | The 2019-03-01 start is ~5.4 months after the data start (N20) |
| 2026-12-07 | `visits` computed at visit grain with narrowed keys | `mart_sales_metrics_period` ran out of memory at 6 GB; now 15 s (a bundle of changes, N16) |
| 2026-12-07 | All 13 metrics `certified` by golden questions | QA gate (N24); the server serves certified metrics only |
| 2026-12-07 | Known limit recorded: BR05 mapping is assumed; real data must confirm it | N7 |
| 2026-12-07 | `compare_periods` on ratio metrics (`avg_item_price`, `online_share`, ...) ranks by mix/rate (`rate_effect`, `mix_effect`, `entering`/`leaving`); alerts A5/A8/A9 refuse under a data scope, A8 no longer scores days after the last data day; A5/A8 de-duplicated across domains (`sales` wins) | Phase 4-5 code review: shares on ratios summed to 187% for `avg_item_price` by channel (N61, N63, N67); no metric value changed |
| 2026-12-07 | Phase 6: playbooks `sales-dropped` and `online-share-jumped` give business context for this domain, written as hypotheses to check (no outside facts about H&M); the skills `analysis-why-sales-changed` and `analysis-weekly-business-review` use these metrics; two draft reports on the synthetic sample | N78, N86 |
