"""Writing the `reco` schema (outside dbt's schemas, so a dbt build never drops it). Idempotent per run."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb

from .data import iso

DDL = {
    "reco_predictions": """CREATE TABLE IF NOT EXISTS reco.reco_predictions (
        customer_id VARCHAR, rank INTEGER, article_id VARCHAR, score DOUBLE, reason VARCHAR,
        model VARCHAR, as_of_date DATE)""",
    "reco_eval": """CREATE TABLE IF NOT EXISTS reco.reco_eval (
        run_id VARCHAR, model VARCHAR, segment_type VARCHAR, segment VARCHAR, customers BIGINT,
        map_at_12 DOUBLE, recall_at_12 DOUBLE, coverage DOUBLE, repurchase_share DOUBLE,
        evaluated_at TIMESTAMP, cutoff_date DATE, validation_start DATE, validation_end DATE)""",
    "reco_runs": """CREATE TABLE IF NOT EXISTS reco.reco_runs (
        run_id VARCHAR, kind VARCHAR, as_of_date DATE, cutoff_date DATE, params_json VARCHAR,
        created_at TIMESTAMP, code_version VARCHAR)""",
}


def ensure_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS reco")
    for ddl in DDL.values():
        con.execute(ddl)


def code_version() -> str:
    """Short hash of the reco sources and config (no git needed)."""
    h = hashlib.sha1()
    root = Path(__file__).parent
    for p in sorted([*root.glob("*.py"), root / "config.yml"]):
        h.update(p.read_bytes())
    return h.hexdigest()[:10]


def serving_run_id(as_of: date) -> str:
    return f"serving_{iso(as_of)}"


def eval_run_id(cutoff: date, val_end: date) -> str:
    return f"eval_{iso(cutoff)}_{iso(val_end)}"


def upsert_run(con, run_id: str, kind: str, as_of: date, cutoff: date, cfg: dict[str, Any]) -> None:
    con.execute("DELETE FROM reco.reco_runs WHERE run_id = ?", [run_id])
    con.execute(
        "INSERT INTO reco.reco_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
        [run_id, kind, as_of, cutoff, json.dumps(cfg, sort_keys=True, default=str), datetime.now(), code_version()],
    )


def clear_predictions(con, as_of: date, model: str) -> None:
    con.execute("DELETE FROM reco.reco_predictions WHERE as_of_date = ? AND model = ?", [as_of, model])


def insert_predictions(con, as_of: date) -> None:
    """Append the engine's current `reco_rec` temp table."""
    con.execute(
        f"""INSERT INTO reco.reco_predictions
        SELECT customer_id, rank, article_id, score, reason, model, DATE '{iso(as_of)}' FROM reco_rec"""
    )
