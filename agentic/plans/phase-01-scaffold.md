# Phase 1 — Scaffold + agent setup

**Goal:** a clean, runnable repository skeleton that every later phase plugs into, with the agent setup complete.
**README sections:** §4, §5, §14, §15
**Entry criteria:** Phase 0 ✅ (or ⚠️ with only the Kaggle download pending).
**Agents:** lead `app-engineer`; also `data-engineer`, `ui-ux-builder`, `docs-writer`, `qa-eval-engineer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `app-engineer` | Complete `pyproject.toml` (dependency groups: core, dev, portal, rag, reco), ruff + pytest config, `.pre-commit-config.yaml` (ruff, gitleaks), `.env.example`, `.gitignore` (`warehouse/data/landing`, `warehouse/data/raw`, `warehouse`, `var`, `logs/runs`, `.venv*`) | `review-code` | `uv sync --all-groups`; `uv run ruff check .` |
| 2 | `app-engineer` | Package skeletons: `mcp_server/src/fdp_mcp/__init__.py`, `reco/`, `rag/`, `apps/portal/` (empty modules with docstrings) | — | `uv run python -c "import fdp_mcp"` |
| 3 | `data-engineer` | `warehouse/dbt/` skeleton: `dbt_project.yml` (vars from `business_rules.yml`, `as_of_date`), `profiles.yml` (targets `sample`, `full`), `generate_schema_name`, mart-contract test macros | `build-dbt-model` | `uv run dbt parse --project-dir warehouse/dbt` |
| 4 | `docs-writer` | `docs/conventions.md` (naming, schemas, mart contract, breaking-change policy); nested `AGENTS.md` in `warehouse/dbt/`, `semantic/`, `mcp_server/`, `apps/portal/`, `reco/`, `rag/`, `warehouse/orchestration/` (≤ 30 lines each, local rules only) | — | `check_docs.py`, `check_agent_setup.py` pass |
| 5 | `ui-ux-builder` | `docs/design/ui-guidelines.md` v0: tokens, components, chart rules | `build-portal-page` | Reviewed screenshot of a token sample page is optional |
| 6 | `qa-eval-engineer` | `tests/unit/test_smoke.py`, `tests/conftest.py` (fake semantic spec fixture) | `build-eval-case` | `uv run pytest tests/unit -q` passes |
| 7 | main session | `git init`, first commit **after asking the user** | — | — |

## Checks
`uv run ruff check .` · `uv run pytest tests/unit -q` · `uv run dbt parse --project-dir warehouse/dbt` · `python agentic/tools/check_agent_setup.py` · `python agentic/tools/check_docs.py` · hooks fire (edit a .py file → ruff warning appears when broken).

## Airflow
No new stage.

## Done when
Fresh clone + `uv sync` + unit tests pass · nested AGENTS.md in place · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-01-scaffold.md. Ask me before git init/commit.
```
