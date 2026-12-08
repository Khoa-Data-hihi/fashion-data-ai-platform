"""fdp_build_pipeline — rebuild fashion-data-ai-platform from the frozen H&M snapshot in one run.

Why Airflow when the data never changes? To rebuild everything in one click, in the right order, with a
visible graph and logs — and to show orchestration. So the DAG is manual-trigger only (schedule=None).

How it fits the project (docs/design.md §16, warehouse/orchestration/airflow/README.md):
- Every task runs the same `uv run ...` command you would run from the CLI. No logic lives in the DAG.
- Stages are switched on as their roadmap phase is finished, through the FDP_STAGES environment variable
  (default: only the stages that exist). Unbuilt stages stay out of the graph instead of failing.
- DuckDB allows one writer and doesn't mix readers with a writer, so every task that opens
  warehouse/db/*.duckdb runs in the `fdp_duckdb` pool (1 slot). Create it once:
      airflow pools set fdp_duckdb 1 "single DuckDB writer"
- Runs in WSL2 (Airflow doesn't run natively on Windows; no Docker by decision).
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

try:  # Airflow 3.x
    from airflow.providers.standard.operators.bash import BashOperator
    from airflow.sdk import DAG, Param, TaskGroup
except ImportError:  # Airflow 2.x
    from airflow import DAG
    from airflow.models.param import Param
    from airflow.operators.bash import BashOperator
    from airflow.utils.task_group import TaskGroup

PROJECT_DIR = os.environ.get("FDP_PROJECT_DIR") or str(Path(__file__).resolve().parents[4])
DUCKDB_POOL = "fdp_duckdb"
TARGET = "{{ params.target }}"
DBT_FULL = f"uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target {TARGET}"
# Staged builds use cautious indirect selection: a test that also needs a model of a LATER task must not
# run yet. Every test runs again in the full build that opens the `quality` stage.
DBT = DBT_FULL + " --indirect-selection=cautious"

# Stage order is fixed; FDP_STAGES chooses which ones are in the graph.
STAGE_ORDER = ["ingest", "transform", "semantic", "ml", "search", "quality"]
DEFAULT_STAGES = "ingest,transform,semantic,ml,search,quality"  # all built (skill: build-airflow-dag)
# reco marts are also built here (empty until the `ml` stage): the semantic check needs their tables.
DOMAINS = ["sales", "customer", "product", "reco"]


def bash(task_id: str, command: str, *, uses_duckdb: bool = False, **kwargs) -> BashOperator:
    """One CLI command per task, run from the project root.

    FDP_TARGET (sample|full) is exported to every task so Python modules and pytest pick the same
    warehouse that dbt builds with --target.
    """
    if uses_duckdb:
        kwargs["pool"] = DUCKDB_POOL
    return BashOperator(
        task_id=task_id,
        bash_command=command,
        cwd=PROJECT_DIR,
        env={"FDP_TARGET": TARGET},
        append_env=True,
        **kwargs,
    )


def stage_ingest() -> None:
    fetch = bash(
        "fetch_data",
        "{% if params.target == 'full' %}uv run python scripts/fetch_data.py"
        "{% else %}echo 'target=sample: using committed warehouse/data/sample'{% endif %}",
    )
    verify = bash(
        "verify_snapshot",
        "{% if params.target == 'full' %}uv run python scripts/fetch_data.py --verify"
        "{% else %}echo 'target=sample: nothing to verify'{% endif %}",
    )
    fetch >> verify


def stage_transform() -> None:
    seed = bash("dbt_seed", f"uv run dbt seed --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target {TARGET}", uses_duckdb=True)
    silver = bash("dbt_build_silver", f"{DBT} -s path:models/silver", uses_duckdb=True)
    definitions = bash("check_definitions", "uv run python scripts/check_definitions.py")
    core = bash("dbt_build_gold_core", f"{DBT} -s path:models/gold/dims path:models/gold/facts", uses_duckdb=True)
    marts = [bash(f"dbt_build_marts_{d}", f"{DBT} -s path:models/gold/marts/{d}", uses_duckdb=True) for d in DOMAINS]
    dictionary = bash("build_data_dictionary", "uv run python scripts/build_data_dictionary.py")
    seed >> silver >> [definitions, core]
    definitions >> dictionary
    core >> marts


def stage_semantic() -> None:
    bash("semantic_check", "uv run python -m fdp_mcp.server --check", uses_duckdb=True)


def stage_ml() -> None:
    build = bash("reco_build", "uv run python -m reco.baselines", uses_duckdb=True)
    evaluate = bash("reco_evaluate", "uv run python -m reco.evaluate", uses_duckdb=True)
    marts = bash("dbt_build_marts_reco", f"{DBT} -s tag:reco", uses_duckdb=True)
    build >> evaluate >> marts


def stage_search() -> None:
    bash("rag_build_index", "uv run python -m rag.build_index", uses_duckdb=True)


def stage_quality() -> None:
    # Full build last: runs every test with all parents present and leaves a complete run_results.json,
    # which alert A2, the Platform page and the data-health report read.
    full = bash("dbt_build_full", DBT_FULL, uses_duckdb=True)
    golden = bash("golden_questions", "uv run pytest tests/integration -q", uses_duckdb=True)
    alerts = bash("alerts_snapshot", "uv run python -m fdp_mcp.alerts", uses_duckdb=True)
    full >> golden >> alerts


STAGE_BUILDERS = {
    "ingest": stage_ingest,
    "transform": stage_transform,
    "semantic": stage_semantic,
    "ml": stage_ml,
    "search": stage_search,
    "quality": stage_quality,
}


def enabled_stages() -> list[str]:
    wanted = {s.strip() for s in os.environ.get("FDP_STAGES", DEFAULT_STAGES).split(",") if s.strip()}
    unknown = wanted - set(STAGE_ORDER)
    if unknown:
        raise ValueError(f"Unknown FDP_STAGES {sorted(unknown)}; valid: {STAGE_ORDER}")
    return [s for s in STAGE_ORDER if s in wanted]


with DAG(
    dag_id="fdp_build_pipeline",
    description="Rebuild fashion-data-ai-platform from the frozen H&M snapshot (manual trigger)",
    schedule=None,
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    tags=["fdp", "duckdb", "dbt"],
    params={
        "target": Param("sample", enum=["sample", "full"],
                        description="sample = committed synthetic data (CI-safe); full = local Kaggle data"),
    },
    doc_md=__doc__,
) as dag:
    previous = None
    for stage in enabled_stages():
        with TaskGroup(group_id=stage) as group:
            STAGE_BUILDERS[stage]()
        if previous is not None:
            previous >> group
        previous = group

    log_run = bash(
        "log_run",
        "mkdir -p logs/runs && echo \"$(date -u +%FT%TZ) run={{ run_id }} target={{ params.target }} "
        "stages=" + ",".join(enabled_stages()) + " — task states: Airflow UI\" >> logs/runs/airflow_pipeline_runs.txt",
        trigger_rule="all_done",
    )
    if previous is not None:
        previous >> log_run
