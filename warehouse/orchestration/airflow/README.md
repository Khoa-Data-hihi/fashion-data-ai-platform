# Airflow (optional) — rebuild the platform in one run

`dags/fdp_build_pipeline.py` rebuilds fashion-data-ai-platform from the frozen H&M snapshot: download/verify →
dbt silver/gold/marts → semantic check → recommendations → RAG index → golden questions + alerts.
It is **optional** (everything also runs from the CLI) and **manual-trigger** (`schedule=None`): the data never changes.

## Why WSL2
Airflow doesn't run natively on Windows, and this project uses no Docker (decision 2026-12-07).
So Airflow runs inside **WSL2 (Ubuntu)**, reading the project folder from the Windows drive.

## Stages
| Stage | Tasks | Built in |
|---|---|---|
| `ingest` | `fetch_data`, `verify_snapshot` (no-ops for `target=sample`) | Phase 0 |
| `transform` | `dbt_seed`, `dbt_build_silver`, `check_definitions`, `build_data_dictionary`, `dbt_build_gold_core`, `dbt_build_marts_<sales, customer, product, reco>` | Phases 2, 4, 5 |
| `semantic` | `semantic_check` (`fdp_mcp.server --check`) | Phase 3 |
| `ml` | `reco_build`, `reco_evaluate`, `dbt_build_marts_reco` | Phase 5 |
| `search` | `rag_build_index` | Phase 6 |
| `quality` | `dbt_build_full`, `golden_questions`, `alerts_snapshot` (writes `var/alerts/snapshot.json`) | Phases 4, 8 |

All six stages are on by default; `FDP_STAGES` (comma-separated) can narrow them.

**Why the order matters** (found by running every command on an empty warehouse):
- Staged dbt tasks use `--indirect-selection=cautious`, so a test that also needs a later model does not run early.
- The `reco` marts are built (empty) in `transform`, because the semantic check needs their tables.
- `quality` opens with a **full** `dbt build`: every test runs with all parents present, and `run_results.json`
  describes the whole project. Alert A2, the Platform page and the data-health report read that file.

Every task that opens `warehouse/db/*.duckdb` runs in the pool `fdp_duckdb` with **1 slot**, because DuckDB allows a single writer.
`log_run` always runs (`trigger_rule=all_done`) and appends one line to `logs/runs/airflow_pipeline_runs.txt`.

## Setup (once, inside WSL2)
```bash
# 1. uv + project environment (Linux venv kept apart from the Windows .venv)
curl -LsSf https://astral.sh/uv/install.sh | sh
export FDP_PROJECT_DIR="/mnt/c/path/to/fashion-data-ai-platform"
export UV_PROJECT_ENVIRONMENT=.venv-wsl
cd "$FDP_PROJECT_DIR" && uv sync

# 2. Airflow in its own virtualenv (heavy, separate dependencies). Pick the current 3.x version and
#    its constraints file from the Airflow installation docs.
uv venv ~/airflow-venv --python 3.12 && source ~/airflow-venv/bin/activate
uv pip install "apache-airflow==<3.x version>" --constraint "<constraints URL for that version and Python 3.12>"

# 3. Point Airflow at this repo's DAGs
export AIRFLOW_HOME=~/airflow
# export FDP_STAGES=ingest,transform        # optional: run only some stages
mkdir -p "$AIRFLOW_HOME" && ln -sfn "$FDP_PROJECT_DIR/airflow/dags" "$AIRFLOW_HOME/dags"
airflow standalone                          # prints the UI login; UI at http://localhost:8080
airflow pools set fdp_duckdb 1 "single DuckDB writer"
```
Export `FDP_PROJECT_DIR`, `UV_PROJECT_ENVIRONMENT` and `FDP_STAGES` in the same shell that starts Airflow
(or in `~/.bashrc`), so tasks inherit them. For `target=full`, put the Kaggle key in `~/.kaggle/kaggle.json` inside WSL.

## Run
```bash
airflow dags trigger fdp_build_pipeline --conf '{"target": "sample"}'   # or from the UI: Trigger DAG w/ config
```
Don't run the portal or MCP server against the same warehouse during a run (DuckDB writer lock).

## Check
```bash
python -m py_compile warehouse/orchestration/airflow/dags/fdp_build_pipeline.py   # anywhere (Windows too)
pytest tests/orchestration -q                                    # where Airflow is installed (WSL2)
```
Performance tip: DuckDB on `/mnt/c` is slower than on the Linux filesystem. If builds are slow, clone the repo
into the WSL home directory and set `FDP_PROJECT_DIR` to it.

Maintained with the skill `.claude/skills/build-airflow-dag`.
