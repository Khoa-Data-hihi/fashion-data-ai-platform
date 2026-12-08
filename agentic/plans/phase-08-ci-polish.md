# Phase 8 — CI + polish

**Goal:** green CI from a fresh clone on the synthetic sample, and a portfolio-ready README and showcase.
**README sections:** §14.6, §16 quickstart, §20
**Entry criteria:** Phase 7 ✅.
**Agents:** lead `qa-eval-engineer`; also `docs-writer`, `alignment-auditor`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `qa-eval-engineer` | `.github/workflows/ci.yml`: uv sync, ruff, unit, dbt build (sample), `check_definitions`, `--check`, integration (sample), Playwright, gitleaks, `check_docs`, `check_agent_setup` | `ops-verify-and-log` | CI green on a test branch |
| 2 | `qa-eval-engineer` | `.github/workflows/evals.yml` (manual; Ask AI eval needs the API key secret) | `build-eval-case` | Workflow runs; skips cleanly without key |
| 3 | `docs-writer` | README: diagram, screenshots (aggregates only), quickstart verified, demo script; ADRs in `docs/adr/` | — | Fresh-clone test passes |
| 4 | `docs-writer` | `agentic/README.md` final: how the agents built this project, links to retros and alignment reports | — | `check_docs.py` |
| 5 | `alignment-auditor` | Full-project audit (scope: everything) | `audit-alignment` | Verdict "aligned" |

## Checks
CI green · fresh clone (no Kaggle account) reaches a running portal on sample · full-project alignment audit.

## Airflow
Run the full DAG once with `target=full` in WSL2; record the run in the build log (optional if WSL2 isn't set up).

## Done when
CI green · README portfolio-ready · alignment "aligned" · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-08-ci-polish.md. Ask me before pushing to any remote.
```
