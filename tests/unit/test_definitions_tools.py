"""Unit tests for check_definitions.py and build_data_dictionary.py using a hand-made manifest (no dbt run)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import build_data_dictionary as bdd
import check_definitions as cd


def _col(name: str, **over):
    base = {"name": name, "description": f"{name} desc", "data_type": "varchar", "meta": {"business_name": name.title()}}
    base.update(over)
    return base


def _manifest() -> dict:
    cust = {
        "unique_id": "model.fdp.customers", "resource_type": "model", "name": "customers",
        "fqn": ["fdp", "silver", "hm", "customers"], "description": "Customers table.",
        "meta": {"grain": "one row per customer", "source_file": "customers.csv", "owner": "data"},
        "columns": {"customer_id": _col("customer_id")}, "depends_on": {"nodes": ["source.fdp.hm.customers"]},
    }  # fmt: skip
    tx = {
        "unique_id": "model.fdp.transactions", "resource_type": "model", "name": "transactions",
        "fqn": ["fdp", "silver", "hm", "transactions"], "description": "Transactions table.",
        "meta": {"grain": "one row per unit sold", "owner": "data"},
        "columns": {
            "customer_id": _col("customer_id"),
            "channel": _col("channel", meta={"business_name": "Channel", "allowed_values": ["Store", "Online"]}),
        },
        "depends_on": {"nodes": ["source.fdp.hm.transactions", "model.fdp.customers", "seed.fdp.ref_channel"]},
    }  # fmt: skip
    seed = {
        "unique_id": "seed.fdp.ref_channel", "resource_type": "seed", "name": "ref_channel",
        "fqn": ["fdp", "ref", "ref_channel"], "description": "Channel names.",
        "meta": {"grain": "one row per channel"}, "columns": {"channel": _col("channel")}, "depends_on": {"nodes": []},
    }  # fmt: skip
    selftest = {
        "unique_id": "model.fdp.selftest_x", "resource_type": "model", "name": "selftest_x",
        "fqn": ["fdp", "_macro_selftest", "selftest_x"], "columns": {"a": {"name": "a"}}, "meta": {},
    }  # fmt: skip
    rel = {
        "unique_id": "test.fdp.rel", "resource_type": "test", "attached_node": "model.fdp.transactions",
        "column_name": "customer_id", "config": {"severity": "warn"},
        "test_metadata": {"name": "relationships", "kwargs": {"to": "ref('customers')", "field": "customer_id"}},
        "depends_on": {"nodes": ["model.fdp.customers", "model.fdp.transactions"]},
    }  # fmt: skip
    uniq = {
        "unique_id": "test.fdp.uq", "resource_type": "test", "attached_node": "model.fdp.customers",
        "column_name": "customer_id", "config": {}, "test_metadata": {"name": "unique", "kwargs": {}},
        "depends_on": {"nodes": ["model.fdp.customers"]},
    }  # fmt: skip
    mart = {
        "unique_id": "model.fdp.mart_sales_x", "resource_type": "model", "name": "mart_sales_x",
        "fqn": ["fdp", "gold", "marts", "sales", "mart_sales_x"], "description": "A mart.",
        "meta": {"grain": "one row per period"}, "columns": {"sales": _col("sales", data_type="double")},
        "depends_on": {"nodes": ["model.fdp.customers"]},
    }  # fmt: skip
    helper = {
        "unique_id": "model.fdp.int_sales__x", "resource_type": "model", "name": "int_sales__x",
        "fqn": ["fdp", "gold", "marts", "sales", "int_sales__x"], "columns": {}, "meta": {},
    }  # fmt: skip
    nodes = {n["unique_id"]: n for n in (cust, tx, seed, selftest, rel, uniq, mart, helper)}
    return {"nodes": nodes, "sources": {"source.fdp.hm.customers": {"name": "customers"},
                                        "source.fdp.hm.transactions": {"name": "transactions"}}}  # fmt: skip


def _write(tmp_path: Path, manifest: dict) -> Path:
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(manifest), encoding="utf-8")
    return p


def test_complete_manifest_passes(tmp_path, capsys):
    p = _write(tmp_path, _manifest())
    assert cd.main(["--manifest", str(p), "--no-parse"]) == 0
    assert "100.0%" in capsys.readouterr().out


def test_missing_description_fails_and_names_column(tmp_path, capsys):
    m = _manifest()
    m["nodes"]["model.fdp.transactions"]["columns"]["channel"]["description"] = ""
    p = _write(tmp_path, m)
    assert cd.main(["--manifest", str(p), "--no-parse"]) == 1
    out = capsys.readouterr().out
    assert "transactions.channel: description missing" in out
    assert "100.0%" not in out


def test_missing_grain_and_business_name_fail(tmp_path, capsys):
    m = _manifest()
    del m["nodes"]["seed.fdp.ref_channel"]["meta"]["grain"]
    m["nodes"]["model.fdp.customers"]["columns"]["customer_id"]["meta"] = {}
    p = _write(tmp_path, m)
    assert cd.main(["--manifest", str(p), "--no-parse"]) == 1
    out = capsys.readouterr().out
    assert "ref_channel: model meta.grain missing" in out
    assert "customers.customer_id: meta.business_name missing" in out


def test_selftest_and_int_helpers_are_out_of_scope_but_marts_are_covered():
    names = {n["name"] for n in cd.scoped_nodes(_manifest())}
    assert names == {"customers", "transactions", "ref_channel", "mart_sales_x"}


def test_mart_without_definitions_fails(tmp_path, capsys):
    m = _manifest()
    m["nodes"]["model.fdp.mart_sales_x"]["columns"]["sales"]["meta"] = {}
    p = _write(tmp_path, m)
    assert cd.main(["--manifest", str(p), "--no-parse"]) == 1
    assert "mart_sales_x.sales: meta.business_name missing" in capsys.readouterr().out


def test_no_parse_missing_manifest_exits_2(tmp_path, capsys):
    assert cd.main(["--manifest", str(tmp_path / "missing.json"), "--no-parse"]) == 2
    err = capsys.readouterr().err
    assert "manifest not found" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("sub", ["tests/sales", "seeds/ref"])
def test_stale_detection_covers_tests_and_seeds(tmp_path, sub):
    import os

    project = tmp_path / "warehouse" / "dbt"
    (project / "models").mkdir(parents=True)
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    assert not cd.manifest_is_stale(manifest, project)
    (project / sub).mkdir(parents=True)
    f = project / sub / ("a.csv" if sub.startswith("seeds") else "a.sql")
    f.write_text("x", encoding="utf-8")
    os.utime(f, (manifest.stat().st_mtime + 100,) * 2)
    assert cd.manifest_is_stale(manifest, project)


def test_stale_detection(tmp_path):
    project = tmp_path / "warehouse" / "dbt"
    (project / "models").mkdir(parents=True)
    sql = project / "models" / "a.sql"
    sql.write_text("select 1", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    assert cd.manifest_is_stale(manifest, project)
    manifest.write_text("{}", encoding="utf-8")
    import os

    os.utime(sql, (manifest.stat().st_mtime - 100,) * 2)
    assert not cd.manifest_is_stale(manifest, project)
    os.utime(sql, (manifest.stat().st_mtime + 100,) * 2)
    assert cd.manifest_is_stale(manifest, project)


def test_dictionary_has_table_and_column_rows(tmp_path):
    p = _write(tmp_path, _manifest())
    out = tmp_path / "dict.md"
    assert bdd.main(["--manifest", str(p), "--output", str(out), "--no-parse"]) == 0
    text = out.read_text(encoding="utf-8")
    assert "## transactions" in text and "## customers" in text and "## ref_channel" in text
    assert "| `channel` | varchar | Channel |" in text
    assert "Store, Online" in text
    assert "relationships -> customers.customer_id (warn)" in text
    assert "one row per unit sold" in text


def test_diagram_block_replaced_idempotently(tmp_path):
    p = _write(tmp_path, _manifest())
    readme = tmp_path / "README.md"
    readme.write_text(f"# Title\n\nbefore\n\n{bdd.START}\nOLD\n{bdd.END}\n\nafter\n", encoding="utf-8")
    args = ["--manifest", str(p), "--output", str(tmp_path / "d.md"), "--readme", str(readme), "--diagram", "--no-parse"]
    assert bdd.main(args) == 0
    first = readme.read_text(encoding="utf-8")
    assert "OLD" not in first and "erDiagram" in first and "flowchart LR" in first
    assert first.startswith("# Title\n\nbefore") and first.rstrip().endswith("after")
    assert "customers ||--o{ transactions" in first
    assert "ref_channel ||..o{ transactions" in first
    assert bdd.main(args) == 0
    assert readme.read_text(encoding="utf-8") == first
    assert first.count(bdd.START) == 1


def test_readme_created_with_markers_when_missing(tmp_path):
    p = _write(tmp_path, _manifest())
    readme = tmp_path / "sub" / "README.md"
    args = ["--manifest", str(p), "--output", str(tmp_path / "d.md"), "--readme", str(readme), "--diagram", "--no-parse"]
    assert bdd.main(args) == 0
    text = readme.read_text(encoding="utf-8")
    assert text.startswith("# dbt project") and bdd.START in text and bdd.END in text


def test_deepcopy_not_mutated():
    m = _manifest()
    snapshot = copy.deepcopy(m)
    cd.find_gaps(m)
    bdd.build_dictionary(m)
    assert m == snapshot


@pytest.mark.parametrize("bad", [None, "   ", 5])
def test_blank_values_count_as_gaps(bad):
    m = _manifest()
    m["nodes"]["model.fdp.customers"]["columns"]["customer_id"]["data_type"] = bad
    _, gaps = cd.find_gaps(m)
    assert gaps == ["customers.customer_id: data_type missing"]
