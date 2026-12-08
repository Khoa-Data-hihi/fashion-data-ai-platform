# dbt project

Silver (1:1 typed copies of the H&M sources), gold (dims, facts, marts) and reference seeds, built on DuckDB.
Definitions live in the `_*.yml` files next to the SQL; see [docs/data-dictionary.md](../../docs/data-dictionary.md).
Rules for contributors: [AGENTS.md](AGENTS.md) and [docs/conventions.md](../../docs/conventions.md).

## Purpose

Turn the three frozen H&M tables (transactions, customers, articles) into trustworthy, documented tables that the
semantic layer, the MCP server and the portal read. Every number is a **price index** (not currency, BR01) and the
clock is frozen at `as_of_date` = 2020-09-22.

## How to run

Always from the **repository root** (paths in `profiles.yml` are relative to it; the `warehouse/` folder must exist).

```bash
# sample data (synthetic, committed, fast)
uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target sample
# only the sales domain and everything it needs
uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target sample -s +tag:sales
# full Kaggle data (needs warehouse/data/raw/hm/*.parquet; local only)
uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target full
# checks that go with it
uv run python scripts/check_definitions.py
uv run python scripts/build_data_dictionary.py --diagram
```

DuckDB has one writer: do not build while the portal or the MCP server has the file open.
A third target, `scale`, builds a large synthetic set for performance tests (see [Performance](#performance)).

## Folder map

```
dbt/
├── seeds/ref/                       reference lists (channels, age bands, index-group order)
├── macros/                          generate_schema_name, iso_week_start, age_band, sales_dimensions, period_catalogue, customer/product dimensions, mart tests
├── models/silver/hm/                transactions, customers, articles + sources and definitions
├── models/gold/dims/                dim_date, dim_customer, dim_article
├── models/gold/facts/               fact_sales_line, fact_visit
├── models/gold/marts/sales/         mart_sales_* (4 marts) and int_sales__lines (ephemeral helper)
├── models/gold/marts/customer/      mart_customer_* (4 marts + mart_customer_cohort), int_customer__* (ephemeral)
├── models/gold/marts/product/       mart_product_* (4 marts + mart_product_lifecycle), int_product__article_period (ephemeral)
├── models/gold/_gold__models.yml    definitions of dims and facts
├── models/gold/marts/<domain>/_<domain>__models.yml   definitions of each domain's marts
└── tests/sales|customer|product/    business-rule and reconciliation tests (singular SQL)
```

## Layers

| Layer | Schema | Contents | Rule |
|---|---|---|---|
| Bronze | none (views) | Parquet files read through dbt sources | No logic, never modified |
| Silver | `silver` | `transactions`, `customers`, `articles`, seeds | 1:1 with the source; types and names only; no dedup |
| Gold shared | `gold` | `dim_*`, `fact_*` | Flags, not filters; shared by every domain |
| Marts | `gold` | `mart_<domain>_*` | Domain logic and aggregation; contract enforced |
| Helpers | none (ephemeral) | `int_<domain>__*` | Shared steps between marts; never a table |

## Naming conventions

`dim_` dimension, `fact_` fact at the lowest grain, `mart_<domain>_` mart for one business need,
`int_<domain>__<step>` ephemeral helper, `reco_*` recommendation outputs, `ref_*` seeds. Every sales model is tagged
`sales` (and `gold`), so `-s +tag:sales` builds the domain. Business thresholds come from dbt vars that mirror
`semantic/business_rules.yml`; nothing is hard-coded in SQL.

## The data model in plain words

- **Dimensions** describe things: `dim_date` (one row per calendar day with ISO week and month labels),
  `dim_customer` (who, plus first and last purchase), `dim_article` (what, plus first sale date).
- **Facts** record what happened: `fact_sales_line` (one row per unit sold, never deduplicated) and `fact_visit`
  (one row per customer, day and channel, because the data has no receipt id; BR04).
- **Marts** answer questions fast. They are tables built for the portal and the MCP tools; nobody should query
  silver or the facts for a number that a mart already has.

## The four sales marts (contract, docs/design.md 7.4)

| Mart | Grain | Notes |
|---|---|---|
| `mart_sales_period` | one row per period (LTD, each ISO week, each month) | `period_type`, `period_label`, `period_sort`, `period_start`, `period_end` (capped at as-of), `is_partial`, `data_through` |
| `mart_sales_metrics_period` | period x grid row (see below) | base measures: `sales`, `units`, `visits`, `active_customers`, `online_sales`, `store_sales` |
| `mart_sales_metrics_daily` | day x channel x index group x garment group x age band x club status | additive only: `sales`, `units`, `lines`; no `'(All)'` rows |
| `mart_sales_data_status` | one row per source table | `source`, `latest_at` (true freshness: `max(t_dat)` for transactions; the as-of date for customers and articles), `row_count`, `as_of_date` (frozen clock; `latest_at` <= `as_of_date`), `gold_table`, `gold_row_count` |

All four have `contract: {enforced: true}` with a type on every column. Ratios (online share, average item price,
items per visit, sales per customer) are **not stored**; compute them at query time from the base measures.

### `mart_sales_metrics_period`: the grid rows

The eight dimension columns (`index_group`, `product_group`, `garment_group`, `department`, `colour_group`,
`sales_channel`, `age_band`, `club_member_status`) are text, never null. `'(All)'` means "not split by this
dimension". For each period the grid is:

1. **one total row** with every dimension `'(All)'` (`breakdown = '(All)'`), and
2. **for each dimension, one row per value** with the other seven dimensions `'(All)'` (`breakdown` = the dimension name).

There are no combined breakdowns. Unknown values are `'(unknown)'` (age band: `'Unknown'`). The extra column
`breakdown` tells which grid a row belongs to and is what the test `mart_has_total_row` checks.

**Every row, including `'(All)'`, is computed from the base sales lines, never by summing other rows.**

| Measure | Additive across weeks | Additive across values of one dimension |
|---|---|---|
| `sales`, `units`, `online_sales`, `store_sales` | yes | yes |
| `visits` (distinct customer x day x channel with at least one line in the value) | yes | only for `sales_channel`, `age_band`, `club_member_status`; **no** for product dimensions (one visit can touch several index groups) |
| `active_customers` (distinct customers) | **no** | **no** |

Example with made-up numbers (price index; one period, two breakdowns):

| period_label | breakdown | index_group | sales_channel | sales | visits | active_customers |
|---|---|---|---|---|---|---|
| 2020-W12 | (All) | (All) | (All) | 1000.0 | 90 | 80 |
| 2020-W12 | index_group | Ladieswear | (All) | 600.0 | 60 | 55 |
| 2020-W12 | index_group | Menswear | (All) | 400.0 | 40 | 35 |
| 2020-W12 | sales_channel | (All) | Online | 300.0 | 30 | 28 |

The sales add up (600 + 400 = 1000) but active customers do not (55 + 35 = 90 > 80): 10 customers bought both
Ladieswear and Menswear. This is why the total is computed from the lines.

Period columns: weeks are ISO weeks (Monday start, label `2020-W12`), months are `2020-03`, `LTD` runs from 2018-09-20
to the as-of date. `is_partial` is true for the first and the last period when incomplete (2018-W38 starts before the data, the final
week/month ends at the as-of date); LTD is never partial. Every period of `mart_sales_period` has a `'(All)'` row,
also a period without sales (measures 0).

`is_online` is true only for `'Online'` and `is_store` only for `'Store'` (BR05); an unmapped channel id is
`'(unknown)'` in `sales_channel` and counts in neither `online_sales` nor `store_sales` (silver stops the build first).
Prices are scaled by the source: sums are totals of scaled prices ("Sales (price index)"), compare relative changes only.
BR03: new customers are reported from 2019-03-01, a warm-up of about 5.5-6 months after the data start (month granularity);
`assert_br03_warmup_vars_consistent` keeps `new_customer_start_date` and `warmup_months` consistent.

## The customer and product marts

Same four-mart contract and the same `breakdown` semantics as sales (one total row `'(All)'` per period computed from the
base data, one dimension at a time, no combinations; the daily mart is additive only and has no `'(All)'` rows). They reuse
the macro `period_catalogue()` for `mart_<d>_period` (sales keeps its own copy). Rule values come from vars:
`active_window_days` 90, `lapsed_window_days` 180, `min_visits_for_repeat` 2, `new_customer_start_date`/`warmup_months`,
`launch_warmup_weeks` 8, plus three definition vars that are not business rules yet: `preferred_channel_both_min`/`_max`
(0.4/0.6) and `top_articles_share` (0.01).

**How they differ from sales.** In sales a visit touches several product values, so visits and active customers do not add
up across product dimensions. In `customer` every dimension is a trait of the customer (one value each), and in `product`
every dimension is a trait of the article, so **every count ties exactly across the values of one dimension**; the
non-additivity is across **periods** (a customer or article counts in many weeks). The `'(All)'` row is still computed, not summed.

### customer (`marts/customer/`, tag `customer`)

| Table | Grain | Measures |
|---|---|---|
| `mart_customer_metrics_period` | period x (total row or one of `age_band`, `club_member_status`, `fashion_news_frequency`, `preferred_channel`) | `active_customers`, `new_customers`, `new_customers_unreported`, `returning_customers`, `repeat_customers`, `active_customers_90d`, `lapsed_customers`, `omnichannel_customers`, `store_only_customers`, `online_only_customers`, `visits`, `sales` |
| `mart_customer_metrics_daily` | day x the four dimensions | additive: `new_customers`, `visits`, `sales`, `units` (`sales_channel` is not a grain: a first-day customer can buy in both channels) |
| `mart_customer_cohort` (**extra**, not one of the four marts; has a contract) | first-purchase month x `months_since_first` | `cohort_size`, `active_customers`, `sales`, `is_partial`; retention = `active_customers / cohort_size` at query time |

Definitions: *active* = a purchase in the period (BR02); *new* = first purchase in the period and on/after `new_customer_start_date`
(BR03); *returning* = active with first purchase **before the period start**; `new_customers_unreported` = first purchase in the
period but before the reporting start (warm-up), so `new + unreported + returning = active` on every row (and `new + returning = active`
from 2019-03). *repeat* = at least 2 **visits** in the period (BR10). `active_customers_90d` = a purchase in
`(period_end - 90 days, period_end]`, rolling and independent of the period length (BR02). `lapsed_customers` = purchased at least once by
`period_end` but not in `(period_end - 180 days, period_end]` (BR09). Channel mix: omnichannel = visits in both channels in the period.
`preferred_channel` looks at all of a customer's visits: share of store visits above 0.6 is `store`, below 0.4 is `online`, 40-60% inclusive
is `both` (a static trait over the whole history, so it looks ahead of an earlier period). Ratios (`repeat_rate`, `new_share`,
`omnichannel_share`, `sales_per_customer`) are computed at query time. Customers who never purchased appear in no measure.

### product (`marts/product/`, tag `product`)

| Table | Grain | Measures |
|---|---|---|
| `mart_product_metrics_period` | period x (total row or one of `index_group`, `product_type`, `garment_group`, `colour_group`, `department`) | `articles_sold`, `new_articles`, `sales`, `units`, `top1pct_sales`, `top1pct_articles` |
| `mart_product_metrics_daily` | day x `index_group` x `product_type` | additive: `sales`, `units`, `lines` |
| `mart_product_lifecycle` (**extra**; has a contract) | launch week (`first_sale_week`) x `index_group` x `weeks_since_launch` | `cohort_articles`, `articles_active`, `sales`, `units`, `is_partial`; launch-censored articles excluded |

`new_articles` = first sale in the period and **not** launch-censored (BR08). `articles_sold` counts every article with a sale
(censored ones too; BR08 only restricts `new_articles` and the lifecycle table). **Top 1%:** inside each period x grid row, articles are
ranked by sales descending, ties broken by `article_id` ascending; the top group is exactly `max(1, ceil(0.01 * articles_sold))` articles
(ties at the boundary are not all included, so the result is deterministic); `top1pct_sales` is their sales and
`top1pct_concentration = top1pct_sales / sales` at query time. `top1pct_*` are never additive.

### reco (`marts/reco/`, tag `reco`): three marts, an explicit exception to the four-mart rule

The recommendation domain has **no daily grain**: the engine is evaluated once per evaluation run over a validation window, and a
per-day additive mart would have nothing to hold. So `reco` has **three contracted marts instead of four** (period, metrics_period,
data_status; no `mart_reco_metrics_daily`). The marts keep the same contract style (`contract.enforced`, typed columns, full definitions,
period columns, `breakdown` with `'(All)'`, data status). This exception is deliberate; it applies to `reco` only.

**How Python tables feed dbt.** The tables `reco.reco_predictions`, `reco.reco_eval` and `reco.reco_runs` are built by Python
(`reco.baselines`, `reco.evaluate`) in schema `reco`, outside dbt's `silver`/`gold` schemas. dbt only declares them as **sources**
(`source('reco', ...)`, `_reco__sources.yml`, every column defined) and the marts only SELECT from them; dbt never creates, alters or drops them.
Order: `uv run python -m reco.baselines` -> `uv run python -m reco.evaluate` -> `dbt build -s tag:reco` (both Python steps are idempotent).

| Table | Grain | Measures / columns |
|---|---|---|
| `mart_reco_period` | one row per evaluation run (`period_type` `validation_window`, label `2020-09-16..2020-09-22`) | standard period columns (`period_start` = `validation_start`, `period_end` = `validation_end`, `is_partial` false, `data_through` = run `as_of_date`), `run_id`, `cutoff_date` |
| `mart_reco_metrics_period` | period x `model` x (`'(All)'` or one of `age_band`, `activity_level`, `customer_type`) | `customers_evaluated`, `map_at_12`, `recall_at_12`, `coverage`, `repurchase_share`, `lift_vs_popularity_map` |
| `mart_reco_data_status` | one row per reco table | `source`, `latest_at`, `row_count`, `as_of_date` |

`model` is always a concrete model (`popularity`, `age_band_popularity`, `repurchase`, `bought_together`, `blend`): there is **no cross-model total row**,
so `mart_has_total_row` runs per `run_id` and `model`. Every measure is non-additive and computed in Python; the mart does not aggregate.
`'(All)'` equals the `overall` segment of `reco_eval`. The segments of one dimension are mutually exclusive and cover every evaluated
customer, so `customers_evaluated` adds up to the `'(All)'` row for each dimension. `repurchase_share` is null where undefined (the
`new` segment: no history to repurchase from). `lift_vs_popularity_map` is the one stored ratio: `map_at_12` divided by the `popularity` model's
`map_at_12` of the same run, breakdown and segment (computed in SQL; 1 for popularity itself, null when the popularity MAP is 0).

**Fresh warehouse (CI).** The `on-run-start` hook `ensure_reco_sources` (`macros/reco_guard.sql`) runs `create schema/table if not exists` for the three
tables with the same typed DDL as `reco/store.py`. When the Python engine has not run, the tables are empty, the marts build empty
(`mart_reco_data_status` still lists three rows with `row_count` 0 and null `latest_at`/`as_of_date`) and the tests pass on zero rows, so a whole-project
`dbt build` works on a new warehouse. If the tables exist, the hook changes nothing. Keep the hook DDL in step with `reco/store.py`.
Tests (`tests/reco/`): grain, metric ranges, `'(All)'` ties to `reco_eval`, segment sums, `blend` and `popularity` present per period, lift,
period coverage, freshness (no data after `as_of_date`; the latest run ends on `as_of_date`).

## Tests

- **Generic (YAML)**: `not_null`, `unique`, `accepted_values` for allowed values; `relationships` (severity warn) in silver.
- **Mart contract**: `mart_has_total_row` (`mart_sales_metrics_period.breakdown`: exactly one total row per period),
  `mart_no_total_rows` (every dimension of `mart_sales_metrics_daily`).
- **Business rules** (`tests/sales/`, names from `semantic/business_rules.yml`): `assert_br01_no_net_sales_fields`,
  `assert_br03_new_customer_warmup`, `assert_br03_warmup_vars_consistent`, `assert_br04_visit_grain`, `assert_br05_channel_mapping`,
  `assert_br06_iso_week`, `assert_br07_age_bands`, `assert_br08_launch_warmup`.
- **Reconciliation**: `assert_sales_reconciles_to_silver` (rows and SUM(price) equal silver; dims keep every row;
  data status counts; daily mart totals), `assert_sales_period_totals_additive` (LTD = weeks = months),
  `assert_sales_dimension_additivity` (values add up to `'(All)'` for every dimension and period),
  `assert_sales_active_customers_non_additive` (`'(All)'` <= sum of values everywhere and strictly smaller somewhere),
  `assert_sales_channel_split` (online + store + unknown = sales on every row and on the lines),
  `assert_sales_mart_ties_to_fact_visit` (period-mart visits and LTD active customers tie to `fact_visit` and the lines),
  `assert_sales_period_mart_has_every_period` (a total row for every period), `assert_sales_data_status_freshness`, `assert_sales_metrics_period_grain`
  (unique grid keys, correct breakdown labels).
- **Customer** (`tests/customer/`): `assert_br02_active_window`, `assert_br09_lapsed_window`, `assert_br10_repeat_rate` (each recomputed from the
  facts for every period), `assert_customer_total_equals_base`, `assert_customer_dimension_additivity` (exact tie across each dimension),
  `assert_customer_active_customers_non_additive` (LTD < sum of weeks/months; `new_customers` ties across periods),
  `assert_customer_new_returning_identity`, `assert_customer_cohort_ties_out`, `assert_customer_preferred_channel`,
  `assert_customer_period_mart_has_every_period`, `assert_customer_metrics_period_grain`, `assert_customer_data_status_freshness`.
- **Product** (`tests/product/`): `assert_product_total_equals_base`, `assert_product_dimension_additivity`,
  `assert_product_articles_non_additive`, `assert_product_top1pct`, `assert_product_lifecycle` (censored articles excluded, ties to the lines),
  `assert_product_period_mart_has_every_period`, `assert_product_metrics_period_grain`, `assert_product_data_status_freshness`.
- **Definitions**: `scripts/check_definitions.py` must report 100% for silver, dims, facts and marts.

Diagrams in this folder are Mermaid text; they render on GitHub and in VS Code, so no screenshots are kept.

## Data model

<!-- data-model:start -->
<!-- generated by scripts/build_data_dictionary.py --diagram; do not edit between the markers -->

### Entity relationships

```mermaid
erDiagram
    articles {
        varchar article_id PK
        varchar index_group_name FK
    }
    customers {
        varchar customer_id PK
    }
    dim_article {
        varchar article_id PK
    }
    dim_customer {
        varchar customer_id PK
    }
    dim_date {
        date date_day PK
    }
    fact_sales_line {
    }
    fact_visit {
        varchar visit_key PK
    }
    mart_customer_cohort {
    }
    mart_customer_data_status {
        varchar source PK
    }
    mart_customer_metrics_daily {
    }
    mart_customer_metrics_period {
    }
    mart_customer_period {
    }
    mart_product_data_status {
        varchar source PK
    }
    mart_product_lifecycle {
    }
    mart_product_metrics_daily {
    }
    mart_product_metrics_period {
    }
    mart_product_period {
    }
    mart_reco_data_status {
        varchar source PK
    }
    mart_reco_metrics_period {
    }
    mart_reco_period {
        varchar run_id PK
    }
    mart_sales_data_status {
        varchar source PK
    }
    mart_sales_metrics_daily {
    }
    mart_sales_metrics_period {
    }
    mart_sales_period {
    }
    transactions {
        varchar customer_id FK
        varchar article_id FK
    }
    ref_age_band {
        varchar label PK
        integer sort_order PK
    }
    ref_index_group_order {
        varchar index_group_name PK
        integer sort_order PK
    }
    ref_sales_channel {
        integer sales_channel_id PK
        varchar sales_channel PK
    }
    ref_index_group_order ||--o{ articles : "index_group_name"
    articles ||--o{ transactions : "article_id"
    customers ||--o{ transactions : "customer_id"
    fact_sales_line ||..o{ dim_article : "ref"
    articles ||..o{ dim_article : "ref"
    fact_sales_line ||..o{ dim_customer : "ref"
    customers ||..o{ dim_customer : "ref"
    transactions ||..o{ fact_sales_line : "ref"
    fact_sales_line ||..o{ fact_visit : "ref"
    fact_sales_line ||..o{ mart_customer_data_status : "ref"
    transactions ||..o{ mart_customer_data_status : "ref"
    dim_customer ||..o{ mart_customer_data_status : "ref"
    customers ||..o{ mart_customer_data_status : "ref"
    mart_customer_period ||..o{ mart_customer_metrics_period : "ref"
    dim_date ||..o{ mart_customer_period : "ref"
    fact_sales_line ||..o{ mart_product_data_status : "ref"
    transactions ||..o{ mart_product_data_status : "ref"
    dim_article ||..o{ mart_product_data_status : "ref"
    articles ||..o{ mart_product_data_status : "ref"
    dim_article ||..o{ mart_product_lifecycle : "ref"
    fact_sales_line ||..o{ mart_product_lifecycle : "ref"
    fact_sales_line ||..o{ mart_product_metrics_daily : "ref"
    dim_article ||..o{ mart_product_metrics_daily : "ref"
    mart_product_period ||..o{ mart_product_metrics_period : "ref"
    dim_date ||..o{ mart_product_period : "ref"
    mart_reco_period ||..o{ mart_reco_metrics_period : "ref"
    fact_sales_line ||..o{ mart_sales_data_status : "ref"
    transactions ||..o{ mart_sales_data_status : "ref"
    dim_customer ||..o{ mart_sales_data_status : "ref"
    customers ||..o{ mart_sales_data_status : "ref"
    dim_article ||..o{ mart_sales_data_status : "ref"
    articles ||..o{ mart_sales_data_status : "ref"
    mart_sales_period ||..o{ mart_sales_metrics_period : "ref"
    dim_date ||..o{ mart_sales_period : "ref"
    ref_sales_channel ||..o{ transactions : "ref"
```

### Lineage

```mermaid
flowchart LR
    ref_age_band([ref_age_band])
    ref_index_group_order([ref_index_group_order])
    ref_sales_channel([ref_sales_channel])
    articles --> dim_article
    articles --> mart_product_data_status
    articles --> mart_sales_data_status
    customers --> dim_customer
    customers --> mart_customer_data_status
    customers --> mart_sales_data_status
    dim_article --> int_product__article_period
    dim_article --> int_sales__lines
    dim_article --> mart_product_data_status
    dim_article --> mart_product_lifecycle
    dim_article --> mart_product_metrics_daily
    dim_article --> mart_sales_data_status
    dim_customer --> int_customer__profile
    dim_customer --> int_sales__lines
    dim_customer --> mart_customer_data_status
    dim_customer --> mart_sales_data_status
    dim_date --> mart_customer_period
    dim_date --> mart_product_period
    dim_date --> mart_sales_period
    fact_sales_line --> dim_article
    fact_sales_line --> dim_customer
    fact_sales_line --> fact_visit
    fact_sales_line --> int_product__article_period
    fact_sales_line --> int_sales__lines
    fact_sales_line --> mart_customer_data_status
    fact_sales_line --> mart_product_data_status
    fact_sales_line --> mart_product_lifecycle
    fact_sales_line --> mart_product_metrics_daily
    fact_sales_line --> mart_sales_data_status
    fact_visit --> int_customer__profile
    fact_visit --> int_customer__visits
    int_customer__profile --> mart_customer_cohort
    int_customer__profile --> mart_customer_metrics_daily
    int_customer__profile --> mart_customer_metrics_period
    int_customer__visits --> mart_customer_cohort
    int_customer__visits --> mart_customer_metrics_daily
    int_customer__visits --> mart_customer_metrics_period
    int_product__article_period --> mart_product_metrics_period
    int_sales__lines --> mart_sales_metrics_daily
    int_sales__lines --> mart_sales_metrics_period
    mart_customer_period --> mart_customer_metrics_period
    mart_product_period --> mart_product_metrics_period
    mart_reco_period --> mart_reco_metrics_period
    mart_sales_period --> mart_sales_metrics_period
    ref_sales_channel --> transactions
    src_hm_articles[(hm.articles)] --> articles
    src_hm_customers[(hm.customers)] --> customers
    src_hm_transactions[(hm.transactions)] --> transactions
    src_reco_reco_eval[(reco.reco_eval)] --> mart_reco_data_status
    src_reco_reco_eval[(reco.reco_eval)] --> mart_reco_metrics_period
    src_reco_reco_eval[(reco.reco_eval)] --> mart_reco_period
    src_reco_reco_predictions[(reco.reco_predictions)] --> mart_reco_data_status
    src_reco_reco_runs[(reco.reco_runs)] --> mart_reco_data_status
    src_reco_reco_runs[(reco.reco_runs)] --> mart_reco_period
    transactions --> fact_sales_line
    transactions --> mart_customer_data_status
    transactions --> mart_product_data_status
    transactions --> mart_sales_data_status
```
<!-- data-model:end -->

## Performance

Scale test (Phase 2, step 7), measured on a 14-thread, 32 GB Windows laptop with DuckDB `memory_limit` 6 GB and
4 dbt threads. Synthetic data from `scripts/make_sample.py --customers 200000 --articles 20000 --lines 5000000`
(4.88 M lines, 200 k customers, 20 k articles; generated in 15 s, 101 MB of Parquet). Target `scale`,
`dbt build -s +tag:sales` (136 nodes, all tests passing):

| Metric | Value |
|---|---|
| Wall time, whole build incl. tests | 40 s |
| Slowest model | `mart_sales_metrics_period` 20.6 s (the rest: `fact_visit` 3.3 s, `dim_customer` 1.8 s, `mart_sales_metrics_daily` 1.6 s, `fact_sales_line` 1.6 s, `transactions` 1.5 s) |
| Slowest test | `assert_br04_visit_grain` 2.5 s |
| Process working set (peak, sampled) | about 5.7 GB, i.e. DuckDB filled its 6 GB limit |
| DuckDB file | 622 MB |

**Optimisation (one change, measured on `mart_sales_metrics_period` alone):** the first version counted
`distinct visit_key` and `distinct customer_id` (32 and 64-character strings) in 27 parallel aggregations over the
lines. Before: **out of memory at 6 GB** (even with the other marts idle) and 116 s with 12 GB. After: lines are
pre-aggregated once to the visit grain and to visit x value for the product dimensions, visits become `count(*)`
(a visit lies in one day, channel, age band and club status), keys are narrowed to 128-bit `md5_number`, and
only `active_customers` keeps a distinct count. Result: **15 s at 6 GB**, and it still completes at 2 GB
(21 s, spilling to disk) or with one thread (50 s). Totals are unchanged; all reconciliation tests pass.

**Extrapolation to 31.8 M lines / 1.37 M customers / 105 k articles (x6.5 lines, x6.9 customers, x5.3 articles).**
Assumptions: cost grows linearly with lines (distinct counts and sort/hash spill make it a little worse), the real
visit-to-line ratio is like the synthetic one, and the machine and the 4 threads are the same.

| Item | Estimate |
|---|---|
| Full `dbt build` incl. tests | about 4-6 minutes (linear: 40 s x 6.5 = 4.5 min) |
| `mart_sales_metrics_period` | about 2-3 minutes |
| DuckDB file | about 4 GB (README estimate of 1-3 GB for silver + gold is low) |
| Memory | set `memory_limit` to 10-12 GB on a 16 GB machine; DuckDB spills the rest to disk, 2 GB already worked at the sample scale |

**Is 16 GB RAM plausible?** Yes, with `memory_limit` about 10 GB, `threads` 4 and some disk spill (slower, not failing).
It is not plausible to run the first version of the period mart at that scale. Not measured on the real data; repeat on
`--target full` in Phase 2 step 7.
The scale data and database were deleted after the test (`warehouse/` is git-ignored anyway).

### Spilling to disk: `temp_directory` (scale run, 100 k customers / 2.0 M lines, 287 nodes)

With the default 6 GB limit the first scale build ended with `Cannot switch temporary directory after the current
one has been used` on 25 of 287 nodes (tests and a few models that open a new connection late). Root cause: the
profile set `temp_directory` under `settings:`, which dbt-duckdb re-runs as `SET temp_directory` on **every new
connection**; DuckDB refuses the SET once any connection has spilled. The reported test errors
(`relationships_articles_index_group_name`, `assert_br06_iso_week`, `assert_sales_data_status_freshness`,
`assert_sales_reconciles_to_silver`) were this same infrastructure error, not data problems: they are tests that
happened to start after the first spill, and all pass on the data (0 index groups outside the seed list, max
`t_dat` = as_of_date, `fact_sales_line` vs silver `sum(price)` differs by 2.6e-9 on 68,994, i.e. 4e-14 relative,
against a 1e-6 relative tolerance). Fix: `temp_directory` now lives under `config_options:` (applied once when the
database opens) in every target of `warehouse/dbt/profiles.yml`. Result: full build PASS=287, ERROR=0, 56 s wall, DuckDB file
241 MB, at the default 6 GB and 4 threads (slowest: `assert_br09_lapsed_window` 17 s, `mart_sales_metrics_period`
10.5 s, `mart_customer_metrics_period` 9.9 s, `assert_br10_repeat_rate` 9 s, `assert_customer_total_equals_base`
7.8 s). Extrapolated to 31.8 M lines (x16): about 15-25 minutes and a 3.5-4 GB file.

Recommended settings for a 16 GB machine and the real data: `FDP_DUCKDB_MEMORY_LIMIT=10GB`, `threads: 4` (use 2 if
you see `Out of Memory`; at the scale test 1 GB with 4 threads ran out of memory in `mart_sales_metrics_period`
while spilling itself worked), `temp_directory` on a disk with at least 20 GB free (set an absolute path in
`config_options` if `warehouse/` is on a small drive), and no other process holding the DuckDB file.

### Memory settings and `int_sales__lines` (review round)

`memory_limit` of every target reads `env_var('FDP_DUCKDB_MEMORY_LIMIT', '6GB')` and spill files go to
`warehouse/db/.tmp` (git-ignored with `warehouse/`). On a 16 GB machine try `FDP_DUCKDB_MEMORY_LIMIT=10GB` for the
`full` target (see the extrapolation above).

Measured on the `scale` target (2.0 M lines, 100 k customers, 10 k articles; same laptop, 4 threads, 3 runs each,
`mart_sales_metrics_period` alone): with `int_sales__lines` **ephemeral** 4.29-4.54 s; as a **table** 3.38-3.69 s for
the mart plus 0.72 s to build the table, i.e. 4.1-4.4 s in total. No material gain, so the helper stays ephemeral
(no extra table to keep in sync). Scale data and database were deleted afterwards.
