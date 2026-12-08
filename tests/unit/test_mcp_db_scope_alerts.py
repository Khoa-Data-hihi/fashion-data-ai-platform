"""Database wrapper, scope, alerts and env settings (tiny synthetic DuckDB, no warehouse)."""
import json

import duckdb
import pytest
from fdp_mcp import scope as S
from fdp_mcp.alerts import evaluate_alerts, rule_a1, rule_a2
from fdp_mcp.db import Database, DatabaseError
from fdp_mcp.env import load_settings


def test_db_row_cap_sets_truncated(demo_db):
    db = Database(demo_db, max_rows=2)
    res = db.query("SELECT * FROM gold.mart_demo_metrics_daily ORDER BY date_day")
    assert len(res.rows) == 2 and res.truncated
    res = db.query("SELECT * FROM gold.mart_demo_metrics_daily WHERE date_day = ?", ["2020-03-03"])
    assert len(res.rows) == 1 and not res.truncated


def test_db_is_read_only(demo_db):
    db = Database(demo_db)
    with pytest.raises(DatabaseError):
        db.query("DELETE FROM gold.mart_demo_metrics_daily")
    with pytest.raises(DatabaseError):
        db.query("CREATE TABLE gold.x (a INT)")


def test_db_missing_file_message(tmp_path):
    with pytest.raises(DatabaseError, match="FDP_DUCKDB_PATH"):
        Database(tmp_path / "nope.duckdb").query("SELECT 1")


def test_db_timeout_interrupts(demo_db):
    db = Database(demo_db, timeout_s=0.3)
    with pytest.raises(DatabaseError, match="timeout"):
        db.query("SELECT count(*) FROM range(200000) a, range(200000) b WHERE a.range + b.range = -1")
    assert db.query("SELECT 1").rows == [(1,)]               # connection still usable


def test_db_bound_parameter_is_data_not_sql(demo_db):
    res = Database(demo_db).query("SELECT count(*) FROM gold.mart_demo_metrics_daily WHERE sales_channel = ?",
                                  ["Store' OR '1'='1"])
    assert res.rows == [(0,)]


# ------------------------------------------------------------------------------------------ scope
def test_parse_scope():
    assert S.parse_scope("sales_channel=Store; age_band=25-34, 35-44") == {
        "sales_channel": ("Store",), "age_band": ("25-34", "35-44")}
    assert S.parse_scope("") == {} and S.parse_scope(None) == {}


def test_scope_forces_filter_on_daily(spec):
    with S.request_scope({"sales_channel": ["Store"]}):
        assert S.enforce_daily(spec, None) == {"sales_channel": ["Store"]}
        assert S.enforce_daily(spec, {"channel": "store"}) == {"sales_channel": ["Store"]}
        with pytest.raises(S.ScopeError, match="outside your scope"):
            S.enforce_daily(spec, {"sales_channel": ["Online"]})
    assert S.enforce_daily(spec, None) == {}                 # outside the block: no restriction


def test_scope_period_mart_rules(spec):
    with S.request_scope({"sales_channel": ["Store"]}):
        with pytest.raises(S.ScopeError, match="total row"):
            S.enforce_period(spec, None, None)
        with pytest.raises(S.ScopeError):
            S.enforce_period(spec, "index_group", None)
        _, flt = S.enforce_period(spec, "sales_channel", None)
        assert flt == {"sales_channel": ["Store"]}
        with pytest.raises(S.ScopeError):
            S.enforce_period(spec, "sales_channel", {"sales_channel": ["Online"]})
    with S.request_scope({}):
        assert S.enforce_period(spec, None, None) == (None, {})


def test_scope_from_env(spec, monkeypatch):
    monkeypatch.setenv("FDP_SCOPE", "sales_channel=Online")
    assert S.enforce_daily(spec, None) == {"sales_channel": ["Online"]}
    with S.request_scope({}):                                # request scope wins over the environment
        assert S.enforce_daily(spec, None) == {}


# ------------------------------------------------------------------------------------------ alerts
def _run_results(path, statuses):
    results = [{"unique_id": f"test.fdp.t{i}", "status": s, "failures": 3 if s == "fail" else 0}
               for i, s in enumerate(statuses)]
    path.write_text(json.dumps({"metadata": {"generated_at": "2020-09-22T00:00:00Z"}, "results": results}),
                    encoding="utf-8")
    return path


def test_a1_frozen_clock(spec, demo_db):
    alerts = rule_a1(Database(demo_db), {"demo": spec})
    assert len(alerts) == 1 and alerts[0]["severity"] == "info" and alerts[0]["rule"] == "A1"
    assert alerts[0]["evidence"]["age_days"] == 0 and "frozen" in alerts[0]["title"]
    assert set(alerts[0]) == {"id", "rule", "severity", "title", "evidence", "cause", "action"}


def test_a1_behind_is_warning(spec, tmp_path):
    p = tmp_path / "late.duckdb"
    con = duckdb.connect(str(p))
    con.execute("CREATE SCHEMA gold")
    con.execute("CREATE TABLE gold.mart_demo_data_status AS SELECT 'tx' AS source, DATE '2020-03-10' AS latest_at, "
                "1::BIGINT AS row_count, DATE '2020-03-15' AS as_of_date")
    con.close()
    a = rule_a1(Database(p), {"demo": spec})[0]
    assert a["severity"] == "warning" and a["evidence"]["age_days"] == 5


def test_a1_one_alert_per_source_across_domains(spec, demo_db):
    """The same source table seen by several domains' status marts is one A1 alert, with the domains as evidence."""
    alerts = rule_a1(Database(demo_db), {"demo": spec, "demo2": spec})
    assert len(alerts) == 1
    a = alerts[0]
    assert a["id"] == f"A1:{a['evidence']['source']}" and a["evidence"]["domains"] == ["demo"]
    assert a["evidence"]["age_days"] == 0 and a["severity"] == "info"


def test_a1_merged_source_takes_the_oldest_date(spec, tmp_path):
    p = tmp_path / "two.duckdb"
    con = duckdb.connect(str(p))
    con.execute("CREATE SCHEMA gold")
    con.execute("CREATE TABLE gold.mart_demo_data_status AS SELECT 'tx' AS source, DATE '2020-03-15' AS latest_at, "
                "1::BIGINT AS row_count, DATE '2020-03-15' AS as_of_date")
    con.execute("CREATE TABLE gold.mart_late_data_status AS SELECT 'tx' AS source, DATE '2020-03-12' AS latest_at, "
                "1::BIGINT AS row_count, DATE '2020-03-15' AS as_of_date")
    con.close()
    import dataclasses
    late = dataclasses.replace(spec, domain="late", tables={**spec.tables, "status": "gold.mart_late_data_status"})
    alerts = rule_a1(Database(p), {"demo": spec, "late": late})
    assert len(alerts) == 1 and alerts[0]["severity"] == "warning"
    assert alerts[0]["evidence"]["age_days"] == 3 and alerts[0]["evidence"]["domains"] == ["demo", "late"]


def test_a2_reports_failures_and_warnings(tmp_path):
    alerts, detail = rule_a2(_run_results(tmp_path / "rr.json", ["pass", "fail", "warn", "success", "error"]))
    assert [a["severity"] for a in alerts] == ["critical", "warning", "critical"]
    assert detail == {"nodes": 5, "by_status": {"pass": 1, "fail": 1, "warn": 1, "success": 1, "error": 1}}
    assert rule_a2(_run_results(tmp_path / "ok.json", ["pass", "success"]))[0] == []


def test_evaluate_alerts_isolates_rule_failures(spec, demo_db, tmp_path):
    ok = evaluate_alerts(Database(demo_db), {"demo": spec}, _run_results(tmp_path / "rr.json", ["pass", "fail"]))
    assert ok["rules"]["A1"]["status"] == "ok" and ok["rules"]["A2"]["status"] == "ok"
    assert {a["rule"] for a in ok["alerts"]} == {"A1", "A2"} and ok["as_of_date"] == "2020-03-15"
    # missing run_results: A2 skipped, A1 still reported
    skipped = evaluate_alerts(Database(demo_db), {"demo": spec}, tmp_path / "absent.json")
    assert skipped["rules"]["A2"]["status"] == "skipped" and skipped["rules"]["A1"]["status"] == "ok"
    # broken database: A1 errors, A2 still runs
    broken = evaluate_alerts(Database(tmp_path / "none.duckdb"), {"demo": spec}, tmp_path / "rr.json")
    assert broken["rules"]["A1"]["status"] == "error" and broken["rules"]["A2"]["status"] == "ok"


# ------------------------------------------------------------------------------------------ env
def test_settings_defaults_and_overrides(tmp_path, monkeypatch):
    for k in ("FDP_TARGET", "FDP_DUCKDB_PATH", "FDP_MAX_ROWS", "FDP_QUERY_TIMEOUT_S", "FDP_REQUIRE_CERTIFIED",
              "FDP_SEMANTIC_DIR"):
        monkeypatch.delenv(k, raising=False)
    s = load_settings(tmp_path)
    assert s.target == "sample" and s.duckdb_path == tmp_path / "warehouse" / "db" / "fdp_sample.duckdb"
    assert s.max_rows == 300 and s.query_timeout_s == 30 and s.require_certified is True
    monkeypatch.setenv("FDP_TARGET", "full")
    monkeypatch.setenv("FDP_REQUIRE_CERTIFIED", "false")
    monkeypatch.setenv("FDP_MAX_ROWS", "5000")
    s = load_settings(tmp_path)
    assert s.duckdb_path.name == "fdp.duckdb" and s.require_certified is False and s.max_rows == 300   # hard cap
    monkeypatch.setenv("FDP_DUCKDB_PATH", "warehouse/db/_x.duckdb")
    assert load_settings(tmp_path).duckdb_path == tmp_path / "warehouse" / "db" / "_x.duckdb"
    monkeypatch.setenv("FDP_TARGET", "bogus")
    with pytest.raises(ValueError):
        load_settings(tmp_path)
