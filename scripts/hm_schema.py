"""Single source of truth for the three bronze H&M Parquet files.

Plain module (no project imports) so any script or test can import it.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

AS_OF_DATE = "2020-09-22"
DATA_START = "2018-09-20"

CSV_FILES = {
    "transactions": "transactions_train.csv",
    "customers": "customers.csv",
    "articles": "articles.csv",
}
PARQUET_FILES = {name: f"{name}.parquet" for name in CSV_FILES}

# name -> (DuckDB type, pyarrow type, nullable)
_TX = [
    ("t_dat", "DATE", pa.date32(), False),
    ("customer_id", "VARCHAR", pa.string(), False),
    ("article_id", "VARCHAR", pa.string(), False),
    ("price", "DOUBLE", pa.float64(), False),
    ("sales_channel_id", "INTEGER", pa.int32(), False),
]
_CUST = [
    ("customer_id", "VARCHAR", pa.string(), False),
    ("FN", "DOUBLE", pa.float64(), True),
    ("Active", "DOUBLE", pa.float64(), True),
    ("club_member_status", "VARCHAR", pa.string(), True),
    ("fashion_news_frequency", "VARCHAR", pa.string(), True),
    ("age", "INTEGER", pa.int32(), True),
    ("postal_code", "VARCHAR", pa.string(), False),
]
_ART = [
    ("article_id", "VARCHAR", pa.string(), False),
    ("product_code", "INTEGER", pa.int32(), False),
    ("prod_name", "VARCHAR", pa.string(), False),
    ("product_type_no", "INTEGER", pa.int32(), False),
    ("product_type_name", "VARCHAR", pa.string(), False),
    ("product_group_name", "VARCHAR", pa.string(), False),
    ("graphical_appearance_no", "INTEGER", pa.int32(), False),
    ("graphical_appearance_name", "VARCHAR", pa.string(), False),
    ("colour_group_code", "INTEGER", pa.int32(), False),
    ("colour_group_name", "VARCHAR", pa.string(), False),
    ("perceived_colour_value_id", "INTEGER", pa.int32(), False),
    ("perceived_colour_value_name", "VARCHAR", pa.string(), False),
    ("perceived_colour_master_id", "INTEGER", pa.int32(), False),
    ("perceived_colour_master_name", "VARCHAR", pa.string(), False),
    ("department_no", "INTEGER", pa.int32(), False),
    ("department_name", "VARCHAR", pa.string(), False),
    ("index_code", "VARCHAR", pa.string(), False),
    ("index_name", "VARCHAR", pa.string(), False),
    ("index_group_no", "INTEGER", pa.int32(), False),
    ("index_group_name", "VARCHAR", pa.string(), False),
    ("section_no", "INTEGER", pa.int32(), False),
    ("section_name", "VARCHAR", pa.string(), False),
    ("garment_group_no", "INTEGER", pa.int32(), False),
    ("garment_group_name", "VARCHAR", pa.string(), False),
    ("detail_desc", "VARCHAR", pa.string(), True),
]
_SPECS = {"transactions": _TX, "customers": _CUST, "articles": _ART}

TABLES = tuple(_SPECS)
COLUMNS: dict[str, list[str]] = {t: [c[0] for c in spec] for t, spec in _SPECS.items()}
DUCKDB_CSV_TYPES: dict[str, dict[str, str]] = {t: {c[0]: c[1] for c in spec} for t, spec in _SPECS.items()}
PYARROW_SCHEMAS: dict[str, pa.Schema] = {
    t: pa.schema([pa.field(c[0], c[2], nullable=c[3]) for c in spec]) for t, spec in _SPECS.items()
}


def _same_type(actual: pa.DataType, expected: pa.DataType) -> bool:
    if pa.types.is_string(expected):
        return pa.types.is_string(actual) or pa.types.is_large_string(actual)
    return actual.equals(expected)


def validate_parquet_dir(path: str | Path) -> list[str]:
    """Return human-readable problems for a directory of bronze Parquet files ([] means valid)."""
    base = Path(path)
    problems: list[str] = []
    for table, fname in PARQUET_FILES.items():
        f = base / fname
        if not f.is_file():
            problems.append(f"{table}: missing file {fname}")
            continue
        try:
            schema = pq.read_schema(f)
        except (OSError, pa.ArrowException) as exc:
            problems.append(f"{table}: cannot read {fname}: {exc}")
            continue
        expected = PYARROW_SCHEMAS[table]
        if schema.names != expected.names:
            missing = [n for n in expected.names if n not in schema.names]
            extra = [n for n in schema.names if n not in expected.names]
            detail = f"missing={missing} extra={extra}" if missing or extra else "wrong column order"
            problems.append(f"{table}: wrong column set/order ({detail})")
            continue
        for field in expected:
            actual = schema.field(field.name).type
            if not _same_type(actual, field.type):
                problems.append(f"{table}.{field.name}: type {actual} (expected {field.type})")
    return problems
