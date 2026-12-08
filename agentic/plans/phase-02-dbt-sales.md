# Phase 2 — dbt medallion: `sales`

**Goal:** silver and shared gold models plus the four `sales` marts, fully defined and tested, on both targets.
**README sections:** §2, §6, §7.1, §7.4, §7.6
**Entry criteria:** Phase 1 ✅; `warehouse/data/sample/` committed; full Parquet present locally.
**Agents:** lead `data-engineer`; also `semantic-steward` (definitions review), `qa-eval-engineer`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `data-engineer` | Sources over Parquet (both targets); silver `transactions`, `customers`, `articles`; seeds `ref_sales_channel`, `ref_age_band`, index-group order | `build-dbt-model`, `build-data-definitions` | `dbt build -s path:models/silver` passes on sample |
| 2 | `data-engineer` | Gold `dim_customer`, `dim_article`, `dim_date` (ISO week columns), `fact_sales_line`, `fact_visit` (BR04) | `build-dbt-model`, `build-data-definitions` | Row-count reconciliation: `fact_sales_line` = silver transactions |
| 3 | `data-engineer` | Marts `mart_sales_period`, `_metrics_period` (with `'(All)'`), `_metrics_daily`, `_data_status` | `build-dbt-model` | Contract tests pass |
| 4 | `data-engineer` | `scripts/check_definitions.py`, `scripts/build_data_dictionary.py` | `build-data-definitions` | Coverage 100%; `docs/data-dictionary.md` generated |
| 5 | `semantic-steward` | Review all definitions; flag ambiguous ones | `build-data-definitions` | Review notes resolved |
| 6 | `qa-eval-engineer` | Singular tests: BR04 visit grain, BR06 weeks start Monday, BR07 age bands, total row ≠ sum for distinct counts | `build-eval-case` | Tests fail when the rule is broken (try one mutation) |
| 7 | `data-engineer` | `--target full` build; record timings/memory | `optimize-performance` | Full build completes; numbers in the log |

## Checks
`dbt build -s +tag:sales` on sample and full · `check_definitions.py` · unit tests · code review · alignment audit (scope: dbt ↔ docs/design.md §6/§7 ↔ business rules).

## Airflow
`transform` stage now runs real tasks (sales marts). Keep `customer`/`product` mart tasks — they no-op until Phase 4 creates the folders, or temporarily set `DOMAINS = ["sales"]` (skill `build-airflow-dag`).

## Done when
Both targets build · definitions 100% · rule tests pass · build-log ✅ with full-build timings.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-02-dbt-sales.md. Build on --target sample first, then full.
```
