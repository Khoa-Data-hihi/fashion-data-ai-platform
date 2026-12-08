"""Settings from the environment and the repo's `.env` (python-dotenv). No Windows registry, no secrets needed."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

TARGETS = {"sample": "fdp_sample.duckdb", "full": "fdp.duckdb"}
_TRUE = {"1", "true", "yes", "on"}


def find_repo_root(start: Path | None = None) -> Path:
    """FDP_REPO_ROOT, else the nearest parent (of `start`, this file, or the cwd) that holds AGENTS.md."""
    env = os.environ.get("FDP_REPO_ROOT")
    if env:
        return Path(env).resolve()
    for origin in (start, Path(__file__).resolve(), Path.cwd()):
        if origin is None:
            continue
        for p in [origin, *origin.parents]:
            if (p / "AGENTS.md").is_file() and (p / "semantic").is_dir():
                return p
    raise RuntimeError("Repo root not found: set FDP_REPO_ROOT or run from inside the repository (AGENTS.md).")


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    target: str
    duckdb_path: Path
    max_rows: int = 300
    query_timeout_s: float = 30.0
    require_certified: bool = True

    semantic_override: Path | None = None

    @property
    def semantic_dir(self) -> Path:
        return self.semantic_override or self.repo_root / "semantic"

    @property
    def manifest_path(self) -> Path:
        return self.repo_root / "warehouse" / "dbt" / "target" / "manifest.json"

    @property
    def run_results_path(self) -> Path:
        return self.repo_root / "warehouse" / "dbt" / "target" / "run_results.json"

    @property
    def dbt_project_path(self) -> Path:
        return self.repo_root / "warehouse" / "dbt" / "dbt_project.yml"


def _int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    return int(raw) if raw else default


def load_settings(repo_root: Path | None = None) -> Settings:
    root = repo_root or find_repo_root()
    load_dotenv(root / ".env", override=False)
    target = (os.environ.get("FDP_TARGET") or "sample").strip().lower()
    if target not in TARGETS:
        raise ValueError(f"FDP_TARGET must be one of {sorted(TARGETS)}, got {target!r}")
    override = (os.environ.get("FDP_DUCKDB_PATH") or "").strip()
    if override:
        path = Path(override)
        path = path if path.is_absolute() else root / path
    else:
        path = root / "warehouse" / "db" / TARGETS[target]
    sem = (os.environ.get("FDP_SEMANTIC_DIR") or "").strip()
    return Settings(
        semantic_override=(root / sem if sem and not Path(sem).is_absolute() else Path(sem)) if sem else None,
        repo_root=root,
        target=target,
        duckdb_path=path,
        max_rows=max(1, min(_int("FDP_MAX_ROWS", 300), 300)),
        query_timeout_s=float(_int("FDP_QUERY_TIMEOUT_S", 30)),
        require_certified=(os.environ.get("FDP_REQUIRE_CERTIFIED") or "true").strip().lower() in _TRUE,
    )
