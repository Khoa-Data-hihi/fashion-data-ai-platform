"""Unit tests for scripts/hm_schema.py (no data needed)."""

import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import hm_schema


def _write_all(path: Path, overrides: dict | None = None) -> None:
    for table, schema in hm_schema.PYARROW_SCHEMAS.items():
        s = (overrides or {}).get(table, schema)
        pq.write_table(s.empty_table(), path / hm_schema.PARQUET_FILES[table])


def test_valid_dir(tmp_path):
    _write_all(tmp_path)
    assert hm_schema.validate_parquet_dir(tmp_path) == []


def test_missing_file(tmp_path):
    _write_all(tmp_path)
    (tmp_path / "customers.parquet").unlink()
    assert any("customers" in p and "missing" in p for p in hm_schema.validate_parquet_dir(tmp_path))


def test_missing_column(tmp_path):
    s = hm_schema.PYARROW_SCHEMAS["transactions"]
    _write_all(tmp_path, {"transactions": s.remove(s.get_field_index("price"))})
    assert any("transactions" in p and "price" in p for p in hm_schema.validate_parquet_dir(tmp_path))


def test_integer_article_id(tmp_path):
    s = hm_schema.PYARROW_SCHEMAS["transactions"]
    bad = s.set(s.get_field_index("article_id"), pa.field("article_id", pa.int64()))
    _write_all(tmp_path, {"transactions": bad})
    assert any("article_id" in p for p in hm_schema.validate_parquet_dir(tmp_path))
