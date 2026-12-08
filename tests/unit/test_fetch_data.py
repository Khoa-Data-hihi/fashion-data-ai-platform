"""Unit tests for scripts/fetch_data.py (tiny fake CSVs, no network)."""

import json
import sys
from pathlib import Path

import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fetch_data
import hm_schema

ART_COLS = hm_schema.COLUMNS["articles"]


def _art_row(aid: str) -> str:
    vals = []
    for c in ART_COLS:
        t = hm_schema.DUCKDB_CSV_TYPES["articles"][c]
        vals.append(aid if c == "article_id" else ("1" if t == "INTEGER" else "x"))
    return ",".join(vals)


@pytest.fixture
def dirs(tmp_path):
    landing = tmp_path / "landing"
    landing.mkdir()
    (landing / "transactions_train.csv").write_text(
        "t_dat,customer_id,article_id,price,sales_channel_id\n"
        "2020-01-01,c1,0000000001,0.0508,2\n"
        "2020-01-01,c1,0000000001,0.0508,2\n"
        "2020-09-22,c2,0000000002,0.0338,1\n",
        encoding="utf-8",
    )
    (landing / "customers.csv").write_text(
        "customer_id,FN,Active,club_member_status,fashion_news_frequency,age,postal_code\n"
        "c1,1.0,1.0,ACTIVE,NONE,25,p1\n"
        "c2,,,ACTIVE,NONE,,p2\n",
        encoding="utf-8",
    )
    (landing / "articles.csv").write_text(
        ",".join(ART_COLS) + "\n" + _art_row("0000000001") + "\n" + _art_row("0000000002") + "\n",
        encoding="utf-8",
    )
    return landing, tmp_path / "raw", tmp_path / "snapshot.json"


def _run(dirs, *extra):
    landing, out, snap = dirs
    return fetch_data.main(
        ["--landing-dir", str(landing), "--out-dir", str(out), "--snapshot", str(snap), *extra]
    )


def test_convert_snapshot_verify(dirs, capsys):
    landing, out, snap = dirs
    assert _run(dirs, "--skip-download", "--write-snapshot") == 0
    assert hm_schema.validate_parquet_dir(out) == []

    tx = pq.read_table(out / "transactions.parquet")
    assert tx.num_rows == 3  # duplicates kept
    assert set(tx.column("article_id").to_pylist()) == {"0000000001", "0000000002"}
    assert pq.read_table(out / "customers.parquet").num_rows == 2

    m = json.loads(snap.read_text())
    assert m["schema_version"] == fetch_data.SCHEMA_VERSION
    assert m["source"].endswith("h-and-m-personalized-fashion-recommendations")
    t = m["files"]["transactions"]
    assert t["rows"] == 3 and t["min_t_dat"] == "2020-01-01" and t["max_t_dat"] == "2020-09-22"
    for table, fname in hm_schema.CSV_FILES.items():
        assert m["files"][table]["sha256"] == fetch_data.sha256_file(landing / fname)
    assert "0000000001" not in snap.read_text()  # no data rows in manifest
    assert "0000000001" not in capsys.readouterr().out

    assert _run(dirs, "--verify") == 0


def test_verify_fails_on_tamper(dirs):
    landing, _, _ = dirs
    assert _run(dirs, "--skip-download", "--write-snapshot") == 0
    with (landing / "customers.csv").open("a", encoding="utf-8") as fh:
        fh.write("c3,,,ACTIVE,NONE,30,p3\n")
    assert _run(dirs, "--verify") == 1
    # a plain re-run without --write-snapshot also refuses the changed source
    assert _run(dirs, "--skip-download") == 1


def test_no_snapshot_not_written_without_flag(dirs):
    _, _, snap = dirs
    assert _run(dirs, "--skip-download") == 0
    assert not snap.exists()


def test_missing_credentials_exit_2(dirs, monkeypatch, tmp_path):
    landing, _, _ = dirs
    (landing / "articles.csv").unlink()
    monkeypatch.delenv("KAGGLE_USERNAME", raising=False)
    monkeypatch.delenv("KAGGLE_KEY", raising=False)
    monkeypatch.setenv("KAGGLE_CONFIG_DIR", str(tmp_path / "nokaggle"))
    monkeypatch.setattr(fetch_data, "_kaggle_download", lambda *a, **k: pytest.fail("must not call"))
    assert _run(dirs) == 2


def test_rules_not_accepted_exit_2(dirs, monkeypatch):
    landing, _, _ = dirs
    (landing / "articles.csv").unlink()
    monkeypatch.setenv("KAGGLE_USERNAME", "u")
    monkeypatch.setenv("KAGGLE_KEY", "k")

    def boom(*a, **k):
        raise RuntimeError("403 Client Error: Forbidden")

    monkeypatch.setattr(fetch_data, "_kaggle_download", boom)
    assert _run(dirs) == 2
