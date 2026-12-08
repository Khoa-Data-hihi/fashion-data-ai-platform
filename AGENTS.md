# AGENTS.md — fashion-data-ai-platform

Instructions for any coding agent (Claude Code, Codex, Cursor, Copilot) working in this repo.
Keep this file short; it links out. **`docs/design.md` is the design source of truth.**

## What this project is
A $0, local-first Data & AI platform on the H&M Personalized Fashion Recommendations dataset (Kaggle):
Parquet → dbt-duckdb (silver, gold, marts) → semantic layer (data definitions + metrics + business rules)
→ MCP server `fdp_mcp` → portal (FastAPI + vanilla JS), recommendations (MAP@12), RAG search, optional Ask AI.
Status and phases: docs/design.md §16 Roadmap. Phase plans: `agentic/plans/`.

## Map
| Path | What | Owner agent |
|---|---|---|
| `scripts/`, `warehouse/data/`, `warehouse/dbt/`, `warehouse/orchestration/` | Ingestion, dbt models, data definitions, Airflow DAG | `data-engineer` |
| `semantic/` | Metrics, glossary, business rules, question trees | `semantic-steward` |
| `mcp_server/`, `reco/`, `rag/`, `apps/portal/*.py` | MCP tools, recommendations, search, portal API, Ask AI | `app-engineer` |
| `apps/portal/static/`, `docs/design/` | Portal pages, UI guidelines | `ui-ux-builder` |
| `tests/`, `evals/` | Tests, golden questions, evals | `qa-eval-engineer` |
| `docs/problem-statement.md`, `docs/playbooks/`, `docs/reports/` | Business problems, playbooks, analyses | `business-analyst` |
| `docs/`, `README.md`, `agentic/retros/` | Documentation, ADRs, retros | `docs-writer` |
| `logs/` | Build & test log, alignment reports | `qa-eval-engineer`, `alignment-auditor` |
| `.claude/`, `agentic/` | Agent setup (skills, subagents, hooks, phase plans) | main session |

Code review: `code-reviewer`. Cross-project consistency: `alignment-auditor`. Roster and flows: `agentic/README.md`.

## Commands (all exist except those marked planned)
```bash
uv sync
uv run python scripts/fetch_data.py [--verify]            # needs Kaggle credentials (any auth method); not yet run on the real service
uv run dbt build --project-dir warehouse/dbt --target sample|full   # full needs the real data (not yet run)
uv run python scripts/check_definitions.py
uv run python -m fdp_mcp.server --check
uv run ruff check . && uv run pytest tests/unit -q        # always
uv run pytest tests/integration -q                        # needs a built warehouse
uv run uvicorn apps.portal.main:app --reload              # the portal on http://localhost:8000
python agentic/tools/check_agent_setup.py                 # agent setup is consistent
python agentic/tools/check_docs.py                        # Markdown links/anchors are valid
uv run python scripts/build_lineage_doc.py                # after model changes (dbt parse first)
uv run python scripts/resume_test.py                      # interrupted pipeline recovers (throw-away warehouses)
```
Airflow (optional, WSL2 only): `warehouse/orchestration/airflow/README.md`.

## Hard rules (why in brackets)
- **Never commit, print or paste raw H&M rows.** Only code, synthetic sample and aggregates. [Kaggle rules]
- `price` is a **price index**, never € or $. [scaled in source]
- `article_id` is text (leading zero). Identical transaction rows are real units — **never deduplicate**.
- Weeks are **ISO weeks** (Monday start). `as_of_date` = 2020-09-22.
- Clients never send SQL; MCP SQL is built from YAML-validated identifiers + bound parameters. Serving is read-only.
- **Never sum breakdown rows**; `'(All)'` rows are computed, not summed.
- Every new silver/gold column needs a **data definition**; every metric needs `formula` + `depends_on`;
  rule values live in `semantic/business_rules.yml` and reach SQL through dbt vars. [design §7]
- DuckDB has **one writer**: don't run `dbt build` while the portal/MCP server holds the file.
- No Docker. No cloud storage. Ask AI must stay optional (hidden without `ANTHROPIC_API_KEY`).

## Definition of done (every task)
1. The checks for what you touched pass (skill `ops-verify-and-log` picks them).
2. An entry is added at the top of `logs/build-log.md` — failing or skipped checks are written down, never hidden.
3. If a decision changed, `docs/decisions.md` has a new row (don't rewrite old rows).

Hooks in `.claude/settings.json` **warn only**: a warning means the task is logged as ⚠️ partial until fixed.

## Context tips
Read the `docs/design.md` section for your task, not the whole file. Fetch definitions and numbers through tools/files
(`semantic/`, `warehouse/dbt/models/**/_*.yml`, MCP tools) instead of guessing. Nested `AGENTS.md` files in subfolders add local rules.
