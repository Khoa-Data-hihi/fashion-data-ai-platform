"""DAG integrity tests. Run where Airflow is installed (WSL2): `pytest tests/orchestration -q`.

Skipped automatically on machines without Airflow (Windows, CI on the sample).
"""
from __future__ import annotations

from pathlib import Path

import pytest

# "airflow.models" exists only in the real package, never in a same-named local folder
pytest.importorskip("airflow.models")

try:
    from airflow.models.dagbag import DagBag
except ImportError:  # older layouts
    from airflow.models import DagBag

DAG_FOLDER = Path(__file__).resolve().parents[2] / "warehouse" / "orchestration" / "airflow" / "dags"
ALL_STAGES = "ingest,transform,semantic,ml,search,quality"


def load(monkeypatch, stages: str):
    monkeypatch.setenv("FDP_STAGES", stages)
    bag = DagBag(dag_folder=str(DAG_FOLDER), include_examples=False)
    assert not bag.import_errors, bag.import_errors
    return bag.get_dag("fdp_build_pipeline")


def test_default_stages_parse(monkeypatch):
    dag = load(monkeypatch, "ingest,transform")
    assert dag is not None
    assert dag.max_active_runs == 1
    assert any(t.task_id.startswith("transform.") for t in dag.tasks)
    assert not any(t.task_id.startswith("ml.") for t in dag.tasks)


def test_all_stages_parse_and_duckdb_tasks_use_pool(monkeypatch):
    dag = load(monkeypatch, ALL_STAGES)
    for task in dag.tasks:
        command = getattr(task, "bash_command", "")
        opens_duckdb = any(k in command for k in ("dbt build", "dbt seed", "--check", "reco.", "rag.", "pytest tests/integration", "fdp_mcp.alerts"))
        if opens_duckdb:
            assert task.pool == "fdp_duckdb", f"{task.task_id} opens DuckDB but is not in the fdp_duckdb pool"


def test_log_run_always_runs(monkeypatch):
    dag = load(monkeypatch, ALL_STAGES)
    assert str(dag.get_task("log_run").trigger_rule).endswith("all_done")


def test_unknown_stage_is_rejected(monkeypatch):
    monkeypatch.setenv("FDP_STAGES", "ingest,typo")
    bag = DagBag(dag_folder=str(DAG_FOLDER), include_examples=False)
    assert bag.import_errors, "an unknown stage name should fail DAG parsing"
