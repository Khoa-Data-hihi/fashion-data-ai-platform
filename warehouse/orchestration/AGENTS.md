# AGENTS.md — warehouse/orchestration/

Local rules on top of the root [AGENTS.md](../../AGENTS.md). Owner agent: `data-engineer`. Design: docs/design.md §3, §4.

## Rules
- Airflow is **optional** and runs in WSL2 only. No Docker. Nothing else may depend on it.
- The DAG (`airflow/dags/fdp_build_pipeline.py`) only chains existing commands: fetch/convert, `dbt build`,
  checks, RAG index. It holds no business logic and no rule values.
- DuckDB has one writer: the DAG must not run while the portal or MCP server holds the file.
- DAG code must import without Airflow side effects; keep the DAG integrity test passing.
- Secrets (Kaggle, API keys) come from the environment, never from DAG files or logs.
- Never log raw rows; log counts and durations.
- Setup and run steps live in `warehouse/orchestration/airflow/README.md`.

## Commands
```bash
uv run pytest tests/orchestration -q                   # needs Airflow (WSL2); skipped otherwise
uv run ruff check .
```
Skill: `build-airflow-dag`.
