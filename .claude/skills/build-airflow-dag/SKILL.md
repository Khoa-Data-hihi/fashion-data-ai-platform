---
name: build-airflow-dag
description: Maintains the optional Airflow orchestration of fashion-data-ai-platform (warehouse/orchestration/airflow/dags/fdp_build_pipeline.py, run in WSL2, no Docker) — adding a pipeline stage when a phase finishes, the FDP_STAGES switch, the single-writer DuckDB pool, BashOperator commands that mirror the CLI, and the DAG integrity test. Use it whenever a phase adds a buildable step (dbt domain, semantic check, reco, RAG index, alerts, golden questions), when the DAG fails to parse, or when someone asks to schedule or orchestrate the pipeline.
---

# Maintain the Airflow DAG

Airflow is **optional and manual-trigger** (`schedule=None`): the data is frozen, so the DAG exists to rebuild the
whole platform in one click and to show orchestration skills. Every task runs a command that also works from the CLI.

## Rules
- **One stage = one TaskGroup** in `STAGE_BUILDERS`. Stage order is fixed: ingest → transform → semantic → ml → search → quality.
- A stage is enabled only after its phase passes: add it to the default of `FDP_STAGES` in the DAG and in `warehouse/orchestration/airflow/README.md`.
  Unbuilt stages must stay disabled — a red DAG for missing code teaches nothing.
- Any task that opens `warehouse/db/*.duckdb` uses `pool=DUCKDB_POOL` (1 slot): DuckDB allows one writer and doesn't mix readers with a writer.
- Commands run with `cwd=PROJECT_DIR` and `uv run …`; target comes from the `target` param (`sample` default, `full` locally).
- The final `log_run` task has `trigger_rule="all_done"` so failed runs are logged too.

## Steps
1. Add the task(s) to the stage builder; keep task ids `snake_case`, one command each.
2. Update `FDP_STAGES` default + `warehouse/orchestration/airflow/README.md` stage table.
3. Verify: `python -m py_compile warehouse/orchestration/airflow/dags/fdp_build_pipeline.py`; where Airflow is installed (WSL2)
   `pytest tests/orchestration -q` (DagBag import, no cycles, pool set on DuckDB tasks); then trigger once with `target=sample`.
4. Log with `ops-verify-and-log`, stating whether the DAG was only compiled or actually run.
