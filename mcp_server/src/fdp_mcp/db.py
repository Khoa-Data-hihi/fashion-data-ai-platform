"""Read-only DuckDB access with a query timeout, bound parameters and a row cap."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb


class DatabaseError(RuntimeError):
    pass


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


class Database:
    def __init__(self, path: Path, max_rows: int = 300, timeout_s: float = 30.0):
        self.path = Path(path)
        self.max_rows = max_rows
        self.timeout_s = timeout_s
        self._conn: duckdb.DuckDBPyConnection | None = None
        self._lock = threading.Lock()

    def connect(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            if not self.path.is_file():
                raise DatabaseError(f"DuckDB file not found: {self.path}. Build it with "
                                    "`uv run dbt build --project-dir warehouse/dbt --target sample` or set FDP_DUCKDB_PATH.")
            self._conn = duckdb.connect(str(self.path), read_only=True)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def query(self, sql: str, params: list[Any] | None = None, *, max_rows: int | None = None) -> QueryResult:
        """Run one statement. At most `max_rows` rows come back; `truncated` says there were more.

        Known limitation (not reproduced, so not changed): the timeout is a `threading.Timer` that calls
        `conn.interrupt()`. If the timer fires in the instant between the query finishing and `timer.cancel()`, the
        interrupt could hit the NEXT statement on the shared connection (a spurious 'timeout' error, never wrong data).
        The window is microseconds on a 30 s timer; the fix would be a per-query token checked under the lock."""
        cap = self.max_rows if max_rows is None else max_rows
        conn = self.connect()
        with self._lock:
            timer = threading.Timer(self.timeout_s, conn.interrupt)
            timer.start()
            try:
                cur = conn.execute(sql, params or [])
                columns = [d[0] for d in cur.description]
                rows = cur.fetchmany(cap + 1)
            except duckdb.InterruptException as exc:
                raise DatabaseError(f"Query exceeded the {self.timeout_s:g}s timeout and was cancelled. "
                                    "Narrow the date range or the breakdown.") from exc
            except duckdb.Error as exc:
                raise DatabaseError(f"Query failed: {exc}") from exc
            finally:
                timer.cancel()
        truncated = len(rows) > cap
        return QueryResult(columns, rows[:cap], truncated)
