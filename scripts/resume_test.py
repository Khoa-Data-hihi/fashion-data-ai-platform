"""Prove that the pipeline recovers from interruptions and that a re-run neither duplicates nor changes results.

Two throw-away warehouses are built from the synthetic sample, with the same code, config and cut-off:

  A  uninterrupted: dbt build -> reco.baselines -> reco.evaluate -> dbt build
  B  interrupted:   the process is killed in the middle of each reco write (before COMMIT), then the chain stops
                    after reco.evaluate (before the final dbt build); the whole chain is then run again on the
                    same file, and killed once more while it replaces existing rows.

B must end equal to A. Only the execution timestamps may differ. The project's own warehouse is never touched.

    uv run python scripts/resume_test.py [--keep] [--work-dir DIR]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = "4"
KILLED = 75  # exit code of a deliberately killed step

# Runs a reco step in a child process and kills it (no exception handler, no ROLLBACK) inside its transaction.
CRASH = """
import os, sys
from reco import store, {module} as step
original, calls = store.{function}, []
def crashing(*args, **kwargs):
    original(*args, **kwargs)
    calls.append(1)
    if len(calls) >= {after}:
        os._exit({code})
store.{function} = crashing
step.main(sys.argv[1:])
"""

PROFILE = """fdp:
  target: sample
  outputs:
    sample:
      type: duckdb
      path: '{db}'
      threads: 4
      config_options:
        temp_directory: '{tmp}'
      settings:
        preserve_insertion_order: false
"""

# table -> (columns compared, business key). Execution timestamps are deliberately left out.
COMPARE = {
    "reco.reco_runs": ("run_id, kind, as_of_date, cutoff_date, params_json, code_version", "run_id"),
    "reco.reco_eval": (
        ("run_id, model, segment_type, segment, customers, round(map_at_12, 12), round(recall_at_12, 12), "
         "round(coverage, 12), round(repurchase_share, 12), cutoff_date, validation_start, validation_end"),
        "run_id, model, segment_type, segment"),
    "reco.reco_predictions": (
        "customer_id, model, as_of_date, rank, article_id, reason, round(score, 9)",
        "customer_id, model, as_of_date, rank"),
    "gold.mart_reco_period": ("*", "period_type, period_label"),
    "gold.mart_reco_metrics_period": ("*", "run_id, model, breakdown, age_band, activity_level, customer_type"),
    "gold.mart_reco_data_status": ("source, row_count, as_of_date", "source"),
}


class Warehouse:
    def __init__(self, work: Path, name: str):
        self.dir = work / name
        self.dir.mkdir(parents=True)
        self.db = self.dir / "fdp_sample.duckdb"
        (self.dir / "profiles.yml").write_text(
            PROFILE.format(db=self.db.as_posix(), tmp=(self.dir / "tmp").as_posix()), encoding="utf-8")
        self.env = {**os.environ, "FDP_TARGET": "sample", "FDP_DUCKDB_PATH": str(self.db)}

    def run(self, label: str, command: list[str], expect: int = 0) -> None:
        done = subprocess.run(command, check=False, cwd=ROOT, env=self.env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if done.returncode != expect:
            print((done.stdout + done.stderr)[-3000:])
            raise SystemExit(f"FAIL  {self.dir.name}: {label} exited {done.returncode}, expected {expect}")
        print(f"      {self.dir.name}: {label}" + (" (killed before COMMIT)" if expect == KILLED else ""))

    def dbt_build(self) -> None:
        dbt = shutil.which("dbt") or str(Path(sys.executable).with_name("dbt"))
        self.run("dbt build", [dbt, "build", "--project-dir", "warehouse/dbt", "--profiles-dir", str(self.dir),
                               "--target-path", str(self.dir / "target"), "--log-path", str(self.dir / "logs")])

    def baselines(self) -> None:
        self.run("reco.baselines", [sys.executable, "-m", "reco.baselines", "--chunks", CHUNKS])

    def evaluate(self) -> None:
        self.run("reco.evaluate", [sys.executable, "-m", "reco.evaluate"])

    def crash(self, module: str, function: str, after: int, args: list[str]) -> None:
        code = CRASH.format(module=module, function=function, after=after, code=KILLED)
        self.run(f"reco.{module}", [sys.executable, "-c", code, *args], expect=KILLED)

    def count(self, table: str) -> int:
        with duckdb.connect(str(self.db), read_only=True) as con:
            return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def full_chain(self) -> None:
        self.dbt_build()
        self.baselines()
        self.evaluate()
        self.dbt_build()


def check(ok: bool, text: str, failures: list[str]) -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {text}")
    if not ok:
        failures.append(text)


def differences(a: Path, b: Path) -> dict[str, tuple[int, int, int, int]]:
    """Per table: rows in A, rows in B, rows that differ (both directions), duplicated keys in B."""
    out = {}
    with duckdb.connect() as con:
        con.execute(f"ATTACH '{a.as_posix()}' AS a (READ_ONLY)")
        con.execute(f"ATTACH '{b.as_posix()}' AS b (READ_ONLY)")
        for table, (cols, key) in COMPARE.items():
            one = lambda sql: con.execute(sql).fetchone()[0]
            diff = sum(one(f"SELECT count(*) FROM (SELECT {cols} FROM {x}.{table} EXCEPT ALL "
                           f"SELECT {cols} FROM {y}.{table})") for x, y in (("a", "b"), ("b", "a")))
            dupes = one(f"SELECT count(*) FROM (SELECT 1 FROM b.{table} GROUP BY {key} HAVING count(*) > 1)")
            out[table] = (one(f"SELECT count(*) FROM a.{table}"), one(f"SELECT count(*) FROM b.{table}"), diff, dupes)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work-dir", type=Path, help="where to build the two warehouses (default: a temp folder)")
    ap.add_argument("--keep", action="store_true", help="keep the two warehouses afterwards")
    args = ap.parse_args()
    work = args.work_dir or Path(tempfile.mkdtemp(prefix="fdp_resume_"))
    failures: list[str] = []
    a, b = Warehouse(work, "A"), Warehouse(work, "B")

    print("== A: uninterrupted run")
    a.full_chain()

    print("== B: interrupted run")
    b.dbt_build()
    b.crash("baselines", "insert_predictions", 2, ["--chunks", CHUNKS])
    check(b.count("reco.reco_predictions") == 0, "killed first write of predictions left no partial rows", failures)
    b.baselines()
    b.crash("evaluate", "upsert_run", 1, [])
    check(b.count("reco.reco_eval") == 0, "killed first write of the evaluation left no partial rows", failures)
    b.evaluate()
    print("      B: stop here, before the final dbt build")
    check(b.count("gold.mart_reco_metrics_period") == 0, "reco marts are still empty at the interruption", failures)

    print("== B: run the whole chain again on the same warehouse")
    b.full_chain()
    before = b.count("reco.reco_predictions")
    b.crash("baselines", "insert_predictions", 2, ["--chunks", CHUNKS])
    check(b.count("reco.reco_predictions") == before > 0,
          f"killed replacement of {before} predictions kept the previous rows", failures)

    print("== compare A with B (execution timestamps excluded)")
    for table, (rows_a, rows_b, diff, dupes) in differences(a.db, b.db).items():
        check(rows_a == rows_b > 0 and diff == 0 and dupes == 0,
              f"{table}: rows A={rows_a} B={rows_b}, differing={diff}, duplicate keys={dupes}", failures)

    # The comparison itself must be able to fail: change one rank in a copy of B and expect a difference.
    broken = work / "broken.duckdb"
    shutil.copy(b.db, broken)
    with duckdb.connect(str(broken)) as con:
        con.execute("UPDATE reco.reco_predictions SET article_id = 'x' WHERE rowid = "
                    "(SELECT min(rowid) FROM reco.reco_predictions)")
    check(differences(a.db, broken)["reco.reco_predictions"][2] > 0,
          "self-check: the comparison detects a single changed recommendation", failures)

    if not args.keep and not args.work_dir:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"warehouses kept in {work}")
    print(f"\nresume test: {'PASS' if not failures else f'FAIL ({len(failures)} check(s))'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
