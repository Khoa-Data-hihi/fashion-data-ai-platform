"""PostToolUse hook (warn only): lint the file that was just edited.

- *.py  -> `uv run ruff check <file>` (only once pyproject.toml exists and uv is installed)
- *.md  -> nothing here (check_docs.py runs in ops-verify-and-log)
Never blocks: always exits 0. Problems are returned as additionalContext so the agent sees them
and records them in logs/build-log.md (AGENTS.md: hooks warn only).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def warn(message: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": f"[hook warning — log it as ⚠️ until fixed] {message}",
        }
    }))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    file_path = (payload.get("tool_input") or {}).get("file_path") or ""
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")
    if not file_path.endswith(".py"):
        return 0
    if not (root / "pyproject.toml").exists() or shutil.which("uv") is None:
        return 0  # project not scaffolded yet (before Phase 1) or uv missing: nothing to run
    try:
        result = subprocess.run(
            ["uv", "run", "--quiet", "ruff", "check", file_path],
            cwd=root, capture_output=True, text=True, timeout=80, check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        warn(f"ruff could not run on {file_path}: {exc}")
        return 0
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip().splitlines()[-15:]
        warn(f"ruff found problems in {file_path}:\n" + "\n".join(tail))
    return 0


if __name__ == "__main__":
    sys.exit(main())
