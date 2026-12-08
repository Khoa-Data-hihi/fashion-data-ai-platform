# Phase 5 — Recommendations (the provider's question)

**Goal:** explainable baseline recommenders scored with MAP@12 on the last week, served by MCP tools and the `reco` domain.
**README sections:** §10, §8, §9 (A10)
**Entry criteria:** Phase 4 ✅.
**Agents:** lead `app-engineer`; also `data-engineer`, `semantic-steward`, `qa-eval-engineer`, `business-analyst`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `qa-eval-engineer` | MAP@12 implementation tests with hand-computed cases (incl. fewer than 12 true items, empty history) | `build-eval-case` | Tests written **before** the metric code |
| 2 | `app-engineer` | `reco/candidates.py`, `baselines.py` (popularity, age-band popularity, repurchase, bought-together, blend with reasons), `evaluate.py` → `gold.reco_predictions`, `gold.reco_eval` | `optimize-performance` | Train ≤ 2020-09-15, validate 2020-09-16..22; blend beats popularity |
| 3 | `data-engineer` | `reco` marts (tag `reco`) following the contract | `build-dbt-model` | `dbt build -s tag:reco` |
| 4 | `semantic-steward` | `semantic/reco/metrics.yml` (MAP@12, recall@12, coverage, repurchase share) | `build-metric` | `--check` |
| 5 | `app-engineer` | `recommend_for_customer`, `get_customer_profile`, alert A10 | `build-mcp-tool` | Unit + integration tests |
| 6 | `business-analyst` | Draft report: which segments get weak recommendations and why | — | Report in `docs/reports/` |

## Checks
MAP@12 tests · reco evaluation report · `--check` · golden questions for reco metrics · code review · alignment audit (docs/design.md §10 ↔ reco code ↔ metrics ↔ alert A10).

## Airflow
Enable `ml`: `FDP_STAGES=ingest,transform,semantic,ml,quality`.

## Done when
Blend > popularity on MAP@12 · tools work · build-log ✅ with the scores.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-05-recommendations.md. Tests for MAP@12 first.
```
