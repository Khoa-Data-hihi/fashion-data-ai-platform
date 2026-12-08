# Platform conventions

Rules for every domain and every contributor (person or agent). The
design source of truth is the root [README](../README.md). A new domain follows these rules without core changes.

## 1. Schemas

| Schema | Holds | Who reads it |
|---|---|---|
| bronze (not a schema) | DuckDB views over `warehouse/data/raw/hm/*.parquet`, declared as dbt sources | Silver models only |
| `silver` | Cleaned 1:1 copies of the source tables | Gold models, data engineers |
| `gold` | `dim_*`, `fact_*`, `mart_<domain>_*` | Semantic layer, MCP, portal, reco |
| `reco` | `reco_predictions`, `reco_eval`, `reco_runs`, written by `reco/` (Python), outside dbt's schemas so `dbt build` never drops them; dbt reads them as sources | `gold.mart_reco_*`, MCP |

Serving (MCP, portal, agent) opens the DuckDB file **read-only**. DuckDB has one writer: do not run `dbt build`
while the portal or MCP server holds the file.

## 2. Silver

- **One source table, one silver table, same grain.** Silver casts types, standardises names, maps codes through seeds.
  It applies no business rules and merges no entities.
- **Table name = source table name**, lower case: `transactions`, `customers`, `articles`.
- Column names are snake_case and keep the source name when it already is.
- `article_id` is **text** (leading zero). Identical transaction rows are real units: **never deduplicate**.
- Every silver column has a **data definition** (section 6). Coverage is 100%.

## 3. Gold

| Prefix | Meaning | Rule |
|---|---|---|
| `dim_` | Shared dimension (date, article, customer, channel) | Shared by all domains |
| `fact_` | Shared fact at the lowest useful grain | No domain filters; conditions become columns or flags |
| `mart_<domain>_` | Table built for one business need | Domain logic and aggregation live here |
| `int_<domain>__<step>` | Helper that shares logic between marts | **Ephemeral**, never a table |
| `reco.reco_*` | Recommendation outputs (predictions, MAP@12 evaluation, runs) in schema `reco`, not in `gold` | Written only by `reco/`; dbt only reads them (as sources) |

Domain codes are defined in docs/design.md section 6 and used as dbt tags: `dbt build -s +tag:<domain>`.

### 3.1 Mart contract (docs/design.md 7.4)

Each domain has four marts that the MCP server and portal read. They are an **interface**.

| Mart | Rules |
|---|---|
| `mart_<d>_period` | The period catalogue: `period_type` (ltd/week/month), `period_label`, `period_sort`, `period_start`, `period_end`, `is_partial`, `data_through`. `is_partial` is also true when a period starts before the data starts |
| `mart_<d>_metrics_period` | One row per period x **grid row**. The `breakdown` column names the grid: `'(All)'` = the one total row of the period (all dimension columns `'(All)'`); `'<dimension id>'` = one row per value of that single dimension (the others `'(All)'`). The period catalogue is **left-joined**, so every period has a total row, even with no data. The total is computed from the base data and is **not** the sum of the other rows (distinct counts) |
| `mart_<d>_metrics_daily` | Additive metrics by day, with **several dimensions together** (not one at a time); no `'(All)'` rows, totals are sums. Only the dimensions that make sense (and add up) are carried: sales has five, customer four and no channel, product two. A dimension with `in_daily_mart: false` in the YAML lives in the period mart only |
| `mart_<d>_data_status` | One row per source table: `source`, `latest_at` (the true freshness, `max(t_dat)` of the transactions; never the frozen clock), `row_count`, plus `as_of_date` (the frozen clock), `gold_table`, `gold_row_count`. `latest_at` <= `as_of_date` |

- dbt `contract: {enforced: true}` is on, with a declared type for every column.
- Dimension columns are `text`, not null; unknown is `'(unknown)'` (age band: `'Unknown'`), never NULL. A dimension id equals its mart column name (`index_group`, not `index_group_name`).
- Metric columns are numeric and named exactly as `column` / `daily_column` in the semantic YAML.
- The tests `mart_has_total_row` (on `breakdown`) and `mart_no_total_rows` enforce the total-row rules.
- In the period mart, one dimension at a time; combinations come from the daily mart (additive metrics only).
- **Extra tables** (e.g. `mart_customer_cohort`, `mart_product_lifecycle`) are allowed when a question has another grain. They have their own contract and tests, are listed under `extra_tables` in the metric YAML, and are not one of the four.
- **The `reco` exception:** the reco domain has three marts and no daily mart (evaluation results, not a time series); see the reco section of `warehouse/dbt/README.md`.
- **Never sum breakdown rows**; `'(All)'` rows are computed, not summed.

## 4. dbt layout

```
dbt/
├── seeds/ref/                      ref_*.csv (age bands, channel names, index-group order)
├── macros/                         generate_schema_name, mart-contract tests
├── models/silver/hm/               <source table>.sql, _hm__sources.yml, _hm__models.yml (definitions)
├── models/gold/dims|facts/         dim_*.sql, fact_*.sql
├── models/gold/marts/<domain>/     mart_<domain>_*.sql, int_<domain>__*.sql (ephemeral)
└── tests/<domain>/                 assert_brNN_<slug>.sql (business rules), assert_<domain>_<topic>.sql (the rest)
```

Every model of a domain carries the tag `<domain>`. Targets: `sample` (synthetic) and `full` (Kaggle data).
Helpers are `ephemeral`: measured for `int_sales__lines`, a table was no faster in total (see `warehouse/dbt/README.md`, Performance). The memory problem of `mart_sales_metrics_period` was fixed by visit-grain pre-aggregation, not by materialising helpers.

**Rule and var test convention.** Every business rule with a dbt var gets a singular test `assert_brNN_<slug>` that recomputes the rule from silver and compares it
with the mart; the var value must equal the rule value (`--check` and `tests/unit/test_rules_match_dbt_vars.py` compare them). A rule whose test does not exist is marked `planned`.

**DuckDB profile (`warehouse/dbt/profiles.yml`).** `memory_limit`, `threads` and `temp_directory` are set per target. `temp_directory` must be under **`config_options`**,
not `settings`: dbt-duckdb re-runs `settings` as `SET` on every new connection, and DuckDB refuses to switch the temporary directory once any connection has
spilled ("Cannot switch temporary directory"); guarded by `tests/unit/test_dbt_profiles.py`. On a 16 GB machine use `FDP_DUCKDB_MEMORY_LIMIT=10GB`, 2-4 threads and >= 20 GB free disk
for the full build. Scale builds use their own `--target-path` so a failed run cannot leave a stale `run_results.json` that alert A2 would report.

## 5. Semantic layer (docs/design.md 7.2)

Metrics live in `semantic/<domain>/metrics.yml`.
- File keys: `domain`, `tables` (`period`, `daily`, `periods`, `status`), `period_notes`, optional `extra_tables`, `dimensions`, `metrics`.
- Dimension keys: `column` (equals the dimension id and the mart column), `label`, `total_value`, `synonyms`, `values`, `depends_on`, `in_daily_mart`, `description`.
- Metric keys: `kind` (`period_base` | `period_ratio`), `column`, `daily_column`, `daily_only` (column exists only in the daily mart), `numerator` / `denominator`,
  `percent` (fraction shown x 100), `label`, `unit`, `formula`, `depends_on`, `additivity` (`additive` | `non_additive` | `ratio`), `additive_across` (dimensions across which a
  `non_additive` metric may still be summed, e.g. customers across `age_band`), `grain`, `owner`, `status` (`draft` | `certified` | `deprecated`), `description`.

- Every metric has `formula` and `depends_on`; `depends_on` names only columns that have a data definition.
- A `non_additive` metric is never exposed to summing tools (`query_daily`), except across its `additive_across` dimensions.
- **Certification flow:** a metric starts `draft` and becomes `certified` only after every golden question that names it passes; the file carries a comment
  `# certified <date> by golden questions <ids>`. The QA agent proposes the flip (or makes it after the goldens pass), the semantic-steward owns the file.
- Agents use `certified` metrics by default (`FDP_REQUIRE_CERTIFIED=true`; the override is a Python argument for tests, not an MCP parameter); a `draft` metric is labelled as draft.
- Business terms go in `semantic/glossary.yml`; question trees in `semantic/question_trees/*.yml`.
- Load every YAML you wrote back (`yaml.safe_load` or `scripts/check_semantic_files.py`) before reporting; `python -m fdp_mcp.server --check` validates the YAML against the database.

## 6. Data definitions (docs/design.md 7.1)

One YAML block per model, next to the SQL (`warehouse/dbt/models/**/_*.yml`). Each column has `description`, `data_type`
and `meta.business_name`; add `unit`, `allowed_values`, `caveat`, `source_column` where they apply.
Allowed values come with the matching dbt test. `scripts/check_definitions.py` fails on any gap. Marts count too: coverage includes the `mart_*` columns, not only silver.

## 7. Business rules register (docs/design.md 7.6)

`semantic/business_rules.yml` holds rules BR01-BR12: id, rule, value, why, `used_by`, `enforced_by` (`dbt_var`, `test`), `status`
(`proposed` | `approved`; BR01-BR12 are approved; BR11 and BR12 on 2026-12-08), optional `confirmed` (BR05 is `false`). Rule values reach SQL only through dbt `vars`; a var that differs from its rule value
fails `--check`. A rule becomes `approved` through a `docs/decisions.md` row. Never hard-code a rule value in SQL.

## 8. Changing a number (breaking-change policy)

- Renaming or removing a mart contract column, or changing its type, is **breaking**. The same change must update
  `semantic/<domain>/metrics.yml` and add a change-log entry in `docs/domains/<domain>.md`. Adding a column is not breaking.
- Any change to a definition, formula, or approved rule that moves a reported number also needs a change-log entry.
- Superseded decisions are struck through in the decision log (`docs/decisions.md`), never deleted.

## 9. Time and wording

- Weeks are **ISO weeks** (Monday start); an unfinished week is flagged `is_partial`.
- The frozen clock is `as_of_date` = 2020-09-22. Never use `current_date` in models.
- `price` is a **price index**, never EUR or USD. Write "price index" in labels, docs and answers.
  Net sales are not available (BR01); say so.

## 10. Privacy

- **Never commit, print, log or paste raw H&M rows**, in code, tests, docs, reports, notes or chat. Test fixtures use made-up ids too (no real-looking article ids).
- Allowed: code, the synthetic sample, aggregates. Numbers in docs state period and source.
- `warehouse/data/landing`, `warehouse/data/raw`, `warehouse`, `var`, `logs/runs` are gitignored.
- `customer_id` is pseudonymised in the source; do not try to re-identify it.
- Clients never send SQL: MCP SQL uses YAML-validated identifiers and bound parameters.

## 11. Code style

- Python 3.12, `ruff` with line length 110: `uv run ruff check .` (`ruff format` is not enforced yet; open question in docs/design.md §18).
- Windows: run Python with `-X utf8` when printing non-ASCII (`python -I` ignores `PYTHONIOENCODING`).
- SQL: lower-case keywords are fine, but keep one style per file; CTEs over nested sub-queries.
- Markdown: one fact in one place, link instead of copying. Commands in docs must run at the current phase;
  mark planned ones as planned.

## 12. Git workflow

- Never commit straight to `main`. Branches: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `chore/<topic>`,
  `refactor/<topic>`. Work goes through a PR and CI.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/): `feat(dbt): add dim_article`,
  `fix(mcp): bind date parameter`, `docs: update conventions`.
- Do not commit secrets or `.env`. Pre-commit runs ruff and gitleaks.
- Commits and `git init` happen only when the repository owner asks.

## 13. Definition of done

1. The checks for what you touched pass: `uv run ruff check .`, `uv run pytest tests/unit -q`, plus
   `python agentic/tools/check_docs.py` for Markdown and `python agentic/tools/check_agent_setup.py` for agent files.
2. An entry is added at the top of `logs/build-log.md`; failing or skipped checks are written down.
3. A changed decision gets a new row in the decision log (`docs/decisions.md`).
4. A reported-number change has its change-log entry (section 8).
