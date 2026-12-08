# Phase 4 — `customer` + `product` domains + analytics tools

**Goal:** two more domains, the "why" toolset (breakdown, trend, compare, RCA), question trees and alerts.
**README sections:** §6, §7.5, §8, §9
**Entry criteria:** Phase 3 ✅.
**Agents:** lead `app-engineer`; also `data-engineer`, `semantic-steward`, `business-analyst`, `qa-eval-engineer`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `data-engineer` *(parallel with 2)* | `customer` and `product` marts (BR02, BR03, BR08, BR09, BR10 via vars) | `build-add-domain`, `build-dbt-model`, `build-data-definitions` | `dbt build -s +tag:customer +tag:product` |
| 2 | `business-analyst` *(parallel with 1)* | Question trees: `why_sales_changed`, `why_active_customers_changed`, `why_online_share_changed` | `build-question-tree` | Trees reviewed by semantic-steward |
| 3 | `semantic-steward` | `semantic/customer/`, `semantic/product/` metrics; tree validation | `build-metric`, `build-question-tree` | `--check` passes |
| 4 | `app-engineer` | `get_breakdown`, `get_trend`, `compare_periods`, `analyze_rca` (segment contribution, mix vs rate, KPI-tree split), `get_question_tree`; alerts A1/A2/A5/A8/A9 | `build-mcp-tool` | RCA unit tests with hand-computed fixtures |
| 5 | `qa-eval-engineer` | Golden questions for new metrics and each tree; tests for BR02/BR03/BR09/BR10 | `build-eval-case` | All pass on sample |
| 6 | `business-analyst` | Sanity analysis: RCA of spring 2020 along `why_sales_changed` → draft report | — | Report in `docs/reports/` with draft status |

## Checks
Unit · `--check` · integration on sample and full · RCA explains ≥ 80% of the spring-2020 change at depth ≤ 3 · code review · alignment audit (domains ↔ trees ↔ tools ↔ evals).

## Airflow
Enable `quality`: `FDP_STAGES=ingest,transform,semantic,quality`; all three domain mart tasks active.

## Done when
Three domains live · RCA works on the real COVID shift · golden questions pass · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-04-customer-product-analytics.md. Run steps 1 and 2 in parallel.
```
