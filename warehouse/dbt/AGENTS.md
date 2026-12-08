# AGENTS.md — dbt/

Local rules on top of the root [AGENTS.md](../../AGENTS.md). Owner agent: `data-engineer`. Design: docs/design.md §5, §7.1, §7.4.
Naming and layout: [docs/conventions.md](../../docs/conventions.md).

## Rules
- Schemas `silver` and `gold` only (macro `generate_schema_name`). Silver = source table name, 1:1, no business rules.
- Gold names: `dim_`, `fact_`, `mart_<domain>_`, ephemeral `int_<domain>__`. Python-written `reco.reco_*` tables (schema `reco`) are dbt sources, not models. Tag every model with its domain.
- The four marts per domain (reco: three, no daily) have `contract: {enforced: true}` and typed columns. `metrics_period` has a `breakdown` column and a left-joined period catalogue (a total row for every period); `data_status.latest_at` = `max(t_dat)`. Never rename or remove a contract
  column without updating `semantic/<domain>/metrics.yml` and the change log in the same change.
- Every silver/gold column has `description`, `data_type` and `meta.business_name` in `_*.yml`. Allowed values get a dbt test.
- Rule values come from dbt `vars` (set from `semantic/business_rules.yml`); never hard-code them in SQL.
- `article_id` is text; never deduplicate transactions; weeks are ISO; `as_of_date` = 2020-09-22, no `current_date`.
- `price` is a price index. Never print or commit raw rows.
- DuckDB has one writer: do not build while the portal or MCP server holds the file.
- `temp_directory` goes under `config_options` in `profiles.yml`, never `settings`. Scale builds use their own `--target-path` and warehouse file.
- Tests: `assert_brNN_<slug>` for business rules, `assert_<domain>_<topic>` otherwise (no `NN`).

## Commands
```bash
uv run dbt parse --project-dir warehouse/dbt
uv run dbt build --project-dir warehouse/dbt --target sample     # full needs the Kaggle data (not yet run)
uv run python scripts/check_definitions.py             # coverage of silver, gold and mart columns
```
Skills: `build-dbt-model`, `build-data-definitions`, `build-add-domain`.
