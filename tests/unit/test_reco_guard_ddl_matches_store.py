"""The dbt on-run-start guard (warehouse/dbt/macros/reco_guard.sql) and reco/store.py create the same `reco` tables: same table
names, column names and types. Both DDLs are executed into two in-memory DuckDB databases and compared through
information_schema.columns (no parsing of types by hand)."""
import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]


def _columns(statements):
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA reco")
    for s in statements:
        con.execute(s)
    rows = con.execute("SELECT table_name, ordinal_position, column_name, data_type FROM information_schema.columns "
                       "WHERE table_schema = 'reco' ORDER BY 1, 2").fetchall()
    con.close()
    return rows


def _macro_ddl():
    text = (ROOT / "warehouse" / "dbt" / "macros" / "reco_guard.sql").read_text(encoding="utf-8")
    return re.findall(r'run_query\("(create table if not exists reco\.[^"]+)"\)', text)


def _store_ddl():
    import sys
    sys.path.insert(0, str(ROOT))
    from reco import store
    return list(store.DDL.values())


def test_guard_ddl_matches_store_ddl():
    macro, store = _macro_ddl(), _store_ddl()
    assert len(macro) == len(store) == 3, "the guard macro and reco/store.py must declare the same three reco tables"
    assert _columns(macro) == _columns(store)
