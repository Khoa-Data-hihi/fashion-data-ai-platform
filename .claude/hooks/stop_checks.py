"""Stop hook (warn only): before the agent finishes a turn.

1. If Python files changed since the last check -> run fast unit tests and warn on failure.
2. If project files changed after the newest logs/build-log.md entry -> remind to log the task.
Never blocks (exit 0, no "decision": "block"); warnings go to the user via systemMessage.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", ".venv-wsl", "logs", "var", "db", "raw", "landing", "node_modules",
             "__pycache__", "target", "dbt_packages", ".pytest_cache", ".ruff_cache"}
STAMP = Path("var/.last_stop_check")


def newest_mtime(root: Path, suffixes: tuple[str, ...] | None = None) -> float:
    newest = 0.0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if suffixes and not name.endswith(suffixes):
                continue
            try:
                newest = max(newest, (Path(dirpath) / name).stat().st_mtime)
            except OSError:
                pass
    return newest


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        payload = {}
    if payload.get("stop_hook_active"):
        return 0  # never loop
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")
    warnings: list[str] = []

    # 1. unit tests, only when Python changed since the last run
    py_newest = newest_mtime(root, (".py",))
    stamp = root / STAMP
    last = stamp.stat().st_mtime if stamp.exists() else 0.0
    can_test = (root / "pyproject.toml").exists() and (root / "tests" / "unit").is_dir() and shutil.which("uv")
    if can_test and py_newest > last:
        try:
            result = subprocess.run(
                ["uv", "run", "--quiet", "pytest", "tests/unit", "-q", "-x", "--no-header"],
                cwd=root, capture_output=True, text=True, timeout=280, check=False,
            )
            if result.returncode not in (0, 5):  # 5 = no tests collected
                tail = (result.stdout + result.stderr).strip().splitlines()[-8:]
                warnings.append("unit tests failing:\n" + "\n".join(tail))
        except (subprocess.TimeoutExpired, OSError) as exc:
            warnings.append(f"unit tests could not run: {exc}")
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.touch()

    # 2. build-log reminder
    log = root / "logs" / "build-log.md"
    if log.exists() and newest_mtime(root) > log.stat().st_mtime + 1:
        warnings.append("files changed after the last logs/build-log.md entry — add an entry (skill ops-verify-and-log).")

    if warnings:
        print(json.dumps({"systemMessage": "⚠️ Hook warnings (not blocking):\n- " + "\n- ".join(warnings)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
