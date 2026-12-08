"""Check data-definition coverage (docs/design.md 7.1) from warehouse/dbt/target/manifest.json.

Every column of every silver model, gold dim_/fact_/mart_ model and seed needs a non-empty `description`,
`data_type` and `meta.business_name`; every such model needs `meta.grain`. Exit 1 below 100% coverage.
Reads files only; never touches the warehouse. Prints names and percentages, never data values.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT_DIR = REPO_ROOT / "warehouse" / "dbt"
SOURCE_SUFFIXES = {".sql", ".yml", ".yaml", ".csv"}


def in_scope(node: dict) -> bool:
    """Silver models, gold dim_/fact_/mart_ models and seeds are covered; selftest and int_ helpers are not."""
    rtype = node.get("resource_type")
    if rtype == "seed":
        return True
    if rtype != "model":
        return False
    fqn = node.get("fqn") or []
    if "_macro_selftest" in fqn:
        return False
    if "silver" in fqn[:-1]:
        return True
    return "gold" in fqn[:-1] and str(node.get("name", "")).startswith(("dim_", "fact_", "mart_"))


def scoped_nodes(manifest: dict) -> list[dict]:
    nodes = [n for n in manifest.get("nodes", {}).values() if in_scope(n)]
    return sorted(nodes, key=lambda n: (n.get("resource_type", ""), n.get("name", "")))


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def find_gaps(manifest: dict) -> tuple[int, list[str]]:
    """Return (number of checks, list of human-readable gaps)."""
    checks = 0
    gaps: list[str] = []
    for node in scoped_nodes(manifest):
        name = node["name"]
        checks += 1
        if not _text((node.get("meta") or {}).get("grain")):
            gaps.append(f"{name}: model meta.grain missing")
        columns = node.get("columns") or {}
        if not columns:
            checks += 1
            gaps.append(f"{name}: no columns documented")
        for cname, col in columns.items():
            for label, value in (
                ("description", col.get("description")),
                ("data_type", col.get("data_type")),
                ("meta.business_name", (col.get("meta") or {}).get("business_name")),
            ):
                checks += 1
                if not _text(value):
                    gaps.append(f"{name}.{cname}: {label} missing")
    return checks, gaps


def _newest_source_mtime(project_dir: Path) -> float:
    newest = 0.0
    files = [project_dir / "dbt_project.yml"]
    for sub in ("models", "seeds", "macros", "tests"):
        files += [p for p in (project_dir / sub).rglob("*") if p.suffix in SOURCE_SUFFIXES]  # models, seeds, macros, tests
    for p in files:
        if p.is_file():
            newest = max(newest, p.stat().st_mtime)
    return newest


def manifest_is_stale(manifest_path: Path, project_dir: Path) -> bool:
    return not manifest_path.is_file() or manifest_path.stat().st_mtime < _newest_source_mtime(project_dir)


def ensure_manifest(manifest_path: Path, project_dir: Path) -> None:
    """Run `dbt parse` when the manifest is missing or older than the dbt sources."""
    if not manifest_is_stale(manifest_path, project_dir):
        return
    cmd = [
        sys.executable, "-m", "dbt.cli.main", "parse",
        "--project-dir", str(project_dir), "--profiles-dir", str(project_dir), "--target", "sample",
    ]  # fmt: skip
    print("manifest missing or stale: running dbt parse")
    result = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stdout[-2000:] + result.stderr[-2000:])
        raise SystemExit("dbt parse failed")


def load_manifest(manifest_path: Path, project_dir: Path, parse: bool = True) -> dict:
    if parse:
        ensure_manifest(manifest_path, project_dir)
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project-dir", type=Path, default=DEFAULT_PROJECT_DIR)
    ap.add_argument("--manifest", type=Path, default=None, help="default: <project-dir>/target/manifest.json")
    ap.add_argument("--no-parse", action="store_true", help="never run dbt parse")
    args = ap.parse_args(argv)
    manifest_path = args.manifest or args.project_dir / "target" / "manifest.json"
    if args.no_parse and not manifest_path.is_file():
        print(f"manifest not found: {manifest_path} (run `dbt parse` first or drop --no-parse)", file=sys.stderr)
        return 2
    manifest = load_manifest(manifest_path, args.project_dir, parse=not args.no_parse)

    checks, gaps = find_gaps(manifest)
    nodes = scoped_nodes(manifest)
    coverage = 100.0 if checks == 0 else 100.0 * (checks - len(gaps)) / checks
    print(f"models/seeds checked: {len(nodes)} | checks: {checks} | gaps: {len(gaps)}")
    print(f"definition coverage: {coverage:.1f}%")
    for gap in gaps:
        print(f"  GAP {gap}")
    return 0 if not gaps and checks > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
