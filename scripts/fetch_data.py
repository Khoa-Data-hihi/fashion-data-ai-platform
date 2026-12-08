"""Download the three H&M CSVs, hash them, convert to Parquet, validate (bronze layer).

Usage:
    uv run python scripts/fetch_data.py [--verify] [--skip-download] [--write-snapshot]

Exit codes: 0 ok, 1 verification/validation failure, 2 Kaggle credentials or rules problem.
Only aggregates (counts, bytes, dates) are printed or stored; never raw rows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hm_schema

COMPETITION = "h-and-m-personalized-fashion-recommendations"
SOURCE = f"kaggle competition {COMPETITION}"
SCHEMA_VERSION = 1
ROOT = Path(__file__).resolve().parents[1]

EXIT_OK, EXIT_FAIL, EXIT_KAGGLE = 0, 1, 2


class KaggleSetupError(Exception):
    """Credentials missing or competition rules not accepted (exit code 2)."""


# ---------------------------------------------------------------- download
def _has_credentials() -> bool:
    """True if any credential source that kaggle>=2 understands looks present.

    Sources: KAGGLE_API_TOKEN, KAGGLE_USERNAME + KAGGLE_KEY, ~/.kaggle/access_token, ~/.kaggle/kaggle.json,
    or a non-empty config dir (cached `kaggle auth login` OAuth credentials). KAGGLE_CONFIG_DIR is honoured.
    The real check is api.authenticate(); this only avoids a confusing failure when nothing is configured.
    """
    if os.environ.get("KAGGLE_API_TOKEN"):
        return True
    if os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"):
        return True
    cfg = Path(os.environ.get("KAGGLE_CONFIG_DIR") or (Path.home() / ".kaggle"))
    if (cfg / "kaggle.json").is_file() or (cfg / "access_token").is_file():
        return True
    return cfg.is_dir() and any(cfg.iterdir())


def _kaggle_download(file_name: str, dest: Path) -> None:
    """Download one competition file (may arrive as <file>.zip). Imported lazily; tests mock this."""
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    api.competition_download_file(COMPETITION, file_name, path=str(dest), quiet=True)


def _extract_if_zipped(landing: Path, file_name: str) -> None:
    zpath = landing / f"{file_name}.zip"
    if zpath.is_file():
        with zipfile.ZipFile(zpath) as zf:
            zf.extract(file_name, landing)
        zpath.unlink()


def download_missing(landing: Path) -> None:
    landing.mkdir(parents=True, exist_ok=True)
    missing = [f for f in hm_schema.CSV_FILES.values() if not (landing / f).is_file()]
    if not missing:
        return
    if not _has_credentials():
        raise KaggleSetupError(
            "Kaggle credentials not found. Use ONE of: (a) run `kaggle auth login`; (b) create an API token at "
            "https://www.kaggle.com/settings and set KAGGLE_API_TOKEN or save it as ~/.kaggle/access_token; "
            "(c) legacy: save kaggle.json to ~/.kaggle/ or set KAGGLE_USERNAME and KAGGLE_KEY. Then accept the "
            f"competition rules at https://www.kaggle.com/competitions/{COMPETITION}/rules and re-run this script."
        )
    for fname in missing:
        print(f"downloading {fname} ...")
        try:
            _kaggle_download(fname, landing)
        except Exception as exc:
            status = getattr(exc, "status", None) or getattr(getattr(exc, "response", None), "status_code", None)
            text = str(exc)
            if status in (401, 403) or "403" in text or "401" in text or "Forbidden" in text:
                raise KaggleSetupError(
                    "Kaggle refused the download (HTTP 401/403). Accept the competition rules at "
                    f"https://www.kaggle.com/competitions/{COMPETITION}/rules (and check your API key), "
                    "then re-run this script."
                ) from None
            raise
        _extract_if_zipped(landing, fname)
        if not (landing / fname).is_file():
            raise RuntimeError(f"download finished but {fname} not found in {landing}")


# ---------------------------------------------------------------- hashing / counting
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _connect(memory_limit: str, tmp_dir: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(f"SET memory_limit='{memory_limit}'")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{tmp_dir.as_posix()}'")
    return con


def _csv_source(table: str, csv: Path) -> str:
    types = hm_schema.DUCKDB_CSV_TYPES[table]
    type_map = ", ".join(f"'{c}': '{t}'" for c, t in types.items())
    return f"read_csv('{csv.as_posix()}', header=true, types={{{type_map}}})"


def _select_list(table: str) -> str:
    return ", ".join(f'"{c}"' for c in hm_schema.COLUMNS[table])


def count_csv_rows(con: duckdb.DuckDBPyConnection, table: str, csv: Path) -> int:
    return con.execute(f"SELECT count(*) FROM {_csv_source(table, csv)}").fetchone()[0]


def count_parquet_rows(con: duckdb.DuckDBPyConnection, pq_path: Path) -> int:
    return con.execute(f"SELECT count(*) FROM read_parquet('{pq_path.as_posix()}')").fetchone()[0]


def convert(con: duckdb.DuckDBPyConnection, table: str, csv: Path, pq_path: Path) -> None:
    """Stream CSV -> zstd Parquet with explicit types. Never dedupes."""
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = pq_path.with_suffix(".parquet.tmp")
    con.execute(
        f"COPY (SELECT {_select_list(table)} FROM {_csv_source(table, csv)}) "
        f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION zstd)"
    )
    os.replace(tmp, pq_path)


# ---------------------------------------------------------------- manifest
def build_manifest(con: duckdb.DuckDBPyConnection, landing: Path, hashes: dict[str, str] | None = None) -> dict:
    files: dict[str, dict] = {}
    for table, fname in hm_schema.CSV_FILES.items():
        csv = landing / fname
        entry = {
            "csv": fname,
            "bytes": csv.stat().st_size,
            "sha256": (hashes or {}).get(table) or sha256_file(csv),
            "rows": count_csv_rows(con, table, csv),
            "columns": hm_schema.COLUMNS[table],
        }
        if table == "transactions":
            lo, hi = con.execute(f"SELECT min(t_dat), max(t_dat) FROM {_csv_source(table, csv)}").fetchone()
            entry["min_t_dat"] = lo.isoformat() if lo else None
            entry["max_t_dat"] = hi.isoformat() if hi else None
        files[table] = entry
    return {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": SOURCE,
        "schema_version": SCHEMA_VERSION,
        "files": files,
    }


def _stable(manifest: dict) -> dict:
    return {k: v for k, v in manifest.items() if k != "exported_at"}


def _summary(manifest: dict) -> None:
    for table, e in manifest["files"].items():
        extra = f" t_dat {e['min_t_dat']}..{e['max_t_dat']}" if "min_t_dat" in e else ""
        print(f"  {table}: {e['rows']:,} rows, {e['bytes']:,} bytes, sha256 {e['sha256'][:12]}...{extra}")


# ---------------------------------------------------------------- checks
def check_parquet(con: duckdb.DuckDBPyConnection, landing: Path, out_dir: Path) -> list[str]:
    problems = hm_schema.validate_parquet_dir(out_dir)
    if problems:
        return problems
    for table, fname in hm_schema.CSV_FILES.items():
        n_csv = count_csv_rows(con, table, landing / fname)
        n_pq = count_parquet_rows(con, out_dir / hm_schema.PARQUET_FILES[table])
        if n_csv != n_pq:
            problems.append(f"{table}: row count CSV={n_csv} != Parquet={n_pq}")
    return problems


def verify(args: argparse.Namespace, con: duckdb.DuckDBPyConnection) -> int:
    snap_path = Path(args.snapshot)
    if not snap_path.is_file():
        print(f"ERROR: snapshot {snap_path} not found; run without --verify and with --write-snapshot first.")
        return EXIT_FAIL
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    landing = Path(args.landing_dir)
    bad: list[str] = []
    for table, fname in hm_schema.CSV_FILES.items():
        csv = landing / fname
        expected = snap.get("files", {}).get(table)
        if not csv.is_file():
            bad.append(f"{table}: missing {csv}")
        elif expected is None:
            bad.append(f"{table}: not in snapshot")
        elif sha256_file(csv) != expected["sha256"]:
            bad.append(f"{table}: SHA-256 mismatch for {fname}")
    if not bad:
        bad += check_parquet(con, landing, Path(args.out_dir))
    if not bad:
        for table, e in snap["files"].items():
            n = count_parquet_rows(con, Path(args.out_dir) / hm_schema.PARQUET_FILES[table])
            if n != e["rows"]:
                bad.append(f"{table}: Parquet rows {n} != snapshot rows {e['rows']}")
    if bad:
        print("VERIFY FAILED:")
        for b in bad:
            print(f"  - {b}")
        return EXIT_FAIL
    print("VERIFY OK: CSV hashes match snapshot; Parquet valid; row counts match.")
    return EXIT_OK


# ---------------------------------------------------------------- main
def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch H&M data, convert to Parquet, hash CSVs.")
    p.add_argument("--verify", action="store_true", help="check CSV hashes + Parquet against the snapshot")
    p.add_argument("--skip-download", action="store_true", help="use CSVs already in the landing dir")
    p.add_argument("--landing-dir", default=str(ROOT / "warehouse" / "data" / "landing" / "hm"))
    p.add_argument("--out-dir", default=str(ROOT / "warehouse" / "data" / "raw" / "hm"))
    p.add_argument("--snapshot", default=str(ROOT / "warehouse" / "data" / "snapshot.json"))
    p.add_argument("--memory-limit", default="6GB", help="DuckDB memory limit")
    p.add_argument("--write-snapshot", action="store_true", help="write/overwrite the manifest after success")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    landing, out_dir, snap_path = Path(args.landing_dir), Path(args.out_dir), Path(args.snapshot)
    con = _connect(args.memory_limit, out_dir.parent / ".duckdb_tmp")
    try:
        if args.verify:
            return verify(args, con)

        if not args.skip_download:
            try:
                download_missing(landing)
            except KaggleSetupError as exc:
                print(f"ERROR: {exc}")
                return EXIT_KAGGLE
        absent = [f for f in hm_schema.CSV_FILES.values() if not (landing / f).is_file()]
        if absent:
            print(f"ERROR: missing CSVs in {landing}: {', '.join(absent)}")
            return EXIT_FAIL

        manifest = build_manifest(con, landing)
        for table, fname in hm_schema.CSV_FILES.items():
            print(f"converting {fname} ...")
            convert(con, table, landing / fname, out_dir / hm_schema.PARQUET_FILES[table])
        problems = check_parquet(con, landing, out_dir)
        if problems:
            print("VALIDATION FAILED:")
            for p in problems:
                print(f"  - {p}")
            return EXIT_FAIL
        print("Parquet valid; row counts match CSVs. Manifest:")
        _summary(manifest)

        if snap_path.is_file():
            old = json.loads(snap_path.read_text(encoding="utf-8"))
            if _stable(old) != _stable(manifest) and not args.write_snapshot:
                print(f"ERROR: computed manifest differs from {snap_path}; the source CSVs changed. "
                      "Investigate, or re-run with --write-snapshot to accept.")
                return EXIT_FAIL
        elif not args.write_snapshot:
            print(f"No snapshot at {snap_path}; not written (use --write-snapshot).")
        if args.write_snapshot:
            snap_path.parent.mkdir(parents=True, exist_ok=True)
            snap_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {snap_path}")
        return EXIT_OK
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
