# Domain: product

Status: **built and certified on the synthetic sample** (8 metrics); not yet run on the real H&M data.
Owner: `semantic-steward`, `data-engineer`. Design: [design §6, §7](../design.md#6-domains--metrics). Aggregates only; the sample is synthetic.

## 1. Sources
`silver.transactions`, `silver.articles` (product hierarchy and colour), shared gold `dim_article` (first sale date), `dim_date`. Product text (`detail_desc`) is for the planned RAG, not for the marts.

## 2. Definitions
- **Articles sold** = distinct articles with a sale in the period (censored articles included). Never additive across periods.
- **New articles** = first sale in the period and **not launch-censored**: articles first sold within the first 8 weeks of the data are excluded because they probably launched earlier (BR08).
- **Top 1%** = inside each period x grid row, articles are ranked by sales descending, ties by `article_id` ascending; the top group is exactly `max(1, ceil(0.01 x articles_sold))` articles (BR12, approved 2026-12-08); `top1pct_sales` is their sales, `top1pct_concentration = top1pct_sales / sales` at query time. Rank-based, never additive; descriptive only (no stock or margin data).
- **Lifecycle** = sales and active articles by weeks since launch, per launch week and index group (`mart_product_lifecycle`).

## 3. Rules used
BR01, BR06, BR08, BR12.

## 4. Marts and semantic layer
| Mart | Grain |
|---|---|
| `mart_product_period` | period catalogue |
| `mart_product_metrics_period` | period x grid row; `breakdown` = `'(All)'` or one of index_group, product_type, garment_group, colour_group, department |
| `mart_product_metrics_daily` | day x index_group x product_type; additive only (`sales`, `units`, `lines`) |
| `mart_product_data_status` | one row per source |
| `mart_product_lifecycle` (extra) | first_sale_week x index_group x weeks_since_launch: `cohort_articles`, `articles_active`, `sales`, `units`, `is_partial` |

Each article has one value per dimension, so articles_sold, new_articles, sales and units add up across the values of ONE dimension, not across periods. Metrics: 6 base + 2 ratios (`top1pct_concentration`, `avg_sales_per_article`). Tree: `why_assortment_concentration_changed`.

## 5. Reconciliation (what is tested, how)
`warehouse/dbt/tests/product/`: `assert_product_total_equals_base`, `assert_product_dimension_additivity`, `assert_product_articles_non_additive`, `assert_product_lifecycle`, `assert_product_top1pct` (BR12: exact size and tie-break), `assert_product_metrics_period_grain`, `assert_product_period_mart_has_every_period`, `assert_product_data_status_freshness`; BR08 via `assert_br08_launch_warmup` (sales dir).
Golden questions: `evals/product/golden_questions.yml`, 45 questions including top-1% tie cases. Mutation proof: renaming the `top1pct_sales` column in a temp copy makes 28 questions fail.

## 6. Exports and MCP tools
Same tools as sales through `domain: product`; `analyze_rca` uses only product dimensions. `search_articles` and `similar_articles` are planned (Phase 6).

## 7. Change log
| Date | Change | Why / effect |
|---|---|---|
| 2026-12-07 | Initial build: 4 marts + lifecycle table, 8 metrics, 8 tests (Phase 4 on the sample) | |
| 2026-12-07 | Top-1% definition fixed: `max(1, ceil(1% x articles sold))`, ties by `article_id` | Deterministic boundary (N39) |
| 2026-12-07 | BR12 added as `proposed` with test `assert_product_top1pct` | N42; the user has not approved it |
| 2026-12-08 | BR12 approved by the user (value unchanged: 1%) | User decision |
| 2026-12-07 | All 8 metrics `certified` by golden questions | QA gate (N46) |
| 2026-12-07 | Alert A5 de-duplicated: `sales` and `units` exist in sales and product, reported once (`sales` wins) | N47 |
| 2026-12-07 | Phase 4-5 review fixes that reach this domain: `compare_periods` on ratio metrics (`top1pct_concentration`, `avg_sales_per_article`) uses mix/rate; A8 no longer scores days after the last data day; alerts refuse under a data scope | N61, N63, N67; no metric value changed |
| 2026-12-07 | Phase 6: the search tools (`search_articles`, `similar_articles`) read `silver.articles` (2,000 articles on the sample); playbook `assortment-concentration-rose` and skill `analysis-assortment-review` use this domain; `lifecycle` is not queryable through a tool yet | N76, N78 |
