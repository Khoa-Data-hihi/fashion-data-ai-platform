---
name: build-dbt-model
description: How to add or change a dbt model in fashion-data-ai-platform (dbt-duckdb) — silver 1:1 models over the H&M Parquet sources, gold dims/facts, and the four contracted marts per domain, with naming, tags, vars, tests and data definitions. Use it for any SQL model, source YAML, seed or macro work under dbt/, even a small column change, because every model change ripples into definitions, metrics and evals.
---

# Build a dbt model

## Layers and naming (from `docs/conventions.md`)
| Layer | Folder | Name | Materialisation | Rules |
|---|---|---|---|---|
| Bronze | `models/silver/hm/_hm__sources.yml` | source `hm.<file>` | external Parquet view | no logic |
| Silver | `models/silver/hm/` | `transactions`, `customers`, `articles` | table | 1:1 with source: types, renames, channel/age-band mapping via seeds; **no dedup** of transactions |
| Gold shared | `models/gold/dims`, `facts` | `dim_*`, `fact_*` | table | shared; business conditions as **flags** (`is_new_customer`), not filters |
| Gold mart | `models/gold/marts/<domain>/` | `mart_<d>_period`, `mart_<d>_metrics_period`, `mart_<d>_metrics_daily`, `mart_<d>_data_status` | table, `contract: {enforced: true}` | the 4-mart contract, docs/design.md §7.4 |
| Helpers | same folder | `int_<d>__*` | ephemeral | domain logic steps |

Tag every model of a domain with the domain name (`+tags: [sales]`) so `dbt build -s +tag:sales` works.

## Steps
1. Write the SQL. Read thresholds from vars (`{{ var('active_window_days') }}`) — the var value must equal the rule in `semantic/business_rules.yml`.
   Dates: `as_of_date` var; weeks via `date_trunc('week', d)` (ISO, Monday).
2. Write/extend the YAML next to it with the `build-data-definitions` skill — every column, no exceptions.
3. Tests: `not_null`/`unique`/`accepted_values` where the definition implies them; marts get `mart_has_total_row`
   (`metrics_period`, checked on the `breakdown` column) or `mart_no_total_rows` (`metrics_daily`); add a singular test for each domain rule:
   `warehouse/dbt/tests/<d>/assert_brNN_<slug>.sql` for business rules, `assert_<d>_<topic>.sql` for the rest (no `NN` numbering).
4. Build small first: `uv run dbt build --project-dir warehouse/dbt --target sample -s <model>+`, then `--target full` locally.
5. Run `uv run python scripts/check_definitions.py`. Coverage includes the **mart** columns, not only silver.

## Things that go wrong
- `article_id` read as integer → leading zero lost. Cast to `varchar` in silver.
- Distinct counts summed across days → wrong active customers. Non-additive measures belong in `metrics_period`, not `metrics_daily`.
- The `'(All)'` row computed as a sum of segment rows → wrong for distinct counts. Compute it from the base data.
- A writer lock error → something holds `warehouse/db/*.duckdb` (portal, MCP server, notebook). Close it, don't retry in a loop.

## Hand-off
List changed/added mart columns for `semantic-steward`, then finish with `ops-verify-and-log`.

## Mart rules learned in Phases 2-4
- `metrics_period` has a **`breakdown` column**: `'(All)'` = the one total row of a period; `'<dimension id>'` = one row per value of that single dimension. The total is computed from the base lines.
  `left join` the period catalogue so every period has a total row (also periods without data). Dimension columns are text, never null (`'(unknown)'`, age band `'Unknown'`).
- `metrics_daily` carries several dimensions together, additive measures only, no `'(All)'` rows. `mart_<d>_data_status`: `latest_at` = `max(t_dat)` (not the frozen clock) plus `as_of_date`, `gold_table`, `gold_row_count`, one row per source.
- **Extra tables** (cohort, lifecycle) are allowed for other grains: contract + tests, listed under `extra_tables` in the metric YAML.
- The `reco` domain is the one exception: three marts, no daily mart (see the reco section of `warehouse/dbt/README.md`); its Python tables live in schema `reco` and are dbt **sources**.
- **Ephemeral vs table was measured** (`int_sales__lines`: no material gain from a table), so helpers stay ephemeral; the real memory fix was visit-grain pre-aggregation and `md5_number` keys. Measure before changing materialisation.
- `temp_directory` goes under **`config_options`** in `warehouse/dbt/profiles.yml`, never `settings` (DuckDB refuses to switch it after the first spill).
- **Scale builds** (bigger synthetic data) use their own `--target-path` and warehouse file, so they cannot pollute `warehouse/dbt/target/` (alert A2 reads `run_results.json`).
- A mart column change ripples: update `_<d>__models.yml` definitions, `semantic/<d>/metrics.yml` (via the steward), golden questions and `docs/domains/<d>.md`.
