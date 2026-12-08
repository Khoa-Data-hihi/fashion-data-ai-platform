"""Data access: DuckDB temp tables holding only data <= the cutoff (no leakage).

Reads silver/gold through plain SQL (no per-customer Python). Table names are configurable so unit tests can
use a tiny synthetic database with the same silver/gold layout.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import duckdb
import pyarrow as pa

_IDENT = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)?$")


@dataclass(frozen=True)
class Sources:
    transactions: str = "silver.transactions"   # t_dat, customer_id, article_id
    customers: str = "gold.dim_customer"         # customer_id, age_band
    articles: str = "silver.articles"            # article_id (catalogue)

    def __post_init__(self) -> None:
        for v in (self.transactions, self.customers, self.articles):
            if not _IDENT.match(v):
                raise ValueError(f"invalid table name: {v!r}")


DEFAULT_SOURCES = Sources()


def iso(d: date) -> str:
    return date.fromisoformat(d.isoformat()).isoformat()  # validates; safe to inline as DATE literal


def max_lookback_days(cfg: dict[str, Any]) -> int:
    return max(
        int(cfg["popularity"]["window_days"]), int(cfg["age_band_popularity"]["window_days"]),
        int(cfg["repurchase"]["lookback_days"]), int(cfg["bought_together"]["cooccurrence_lookback_days"]),
        int(cfg["bought_together"]["seed_days"]), int(cfg["activity"]["frequency_window_days"]),
    )


def prepare(
    con: duckdb.DuckDBPyConnection,
    cfg: dict[str, Any],
    cutoff: date,
    targets: Sequence[str] | tuple[date, date] | None = None,
    sources: Sources = DEFAULT_SOURCES,
) -> None:
    """Create temp tables reco_tx (windowed, <= cutoff), reco_cust_band and reco_targets.

    targets: None = every customer with a purchase <= cutoff (serving); (start, end) = customers with a purchase
    in that window (evaluation; the window only selects WHO is scored, it never feeds candidates); or an id list.
    """
    c = iso(cutoff)
    days = max_lookback_days(cfg)
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_tx AS
        SELECT customer_id, article_id, t_dat FROM {sources.transactions}
        WHERE t_dat <= DATE '{c}' AND t_dat > DATE '{c}' - INTERVAL {days} DAY"""
    )
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cust_band AS
        SELECT customer_id, coalesce(age_band, 'Unknown') AS age_band FROM {sources.customers}"""
    )
    if targets is None:
        ids = f"SELECT DISTINCT customer_id FROM {sources.transactions} WHERE t_dat <= DATE '{c}'"
    elif isinstance(targets, tuple):
        ids = (f"SELECT DISTINCT customer_id FROM {sources.transactions} "
               f"WHERE t_dat BETWEEN DATE '{iso(targets[0])}' AND DATE '{iso(targets[1])}'")
    else:
        con.register("reco_given_ids", pa.table({"customer_id": pa.array(list(targets), pa.string())}))
        ids = "SELECT DISTINCT customer_id FROM reco_given_ids"
    a = cfg["activity"]
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_targets AS
        WITH ids AS ({ids}),
        hist AS (SELECT customer_id, max(t_dat) AS last_dat FROM {sources.transactions}
                 WHERE t_dat <= DATE '{c}' AND customer_id IN (SELECT customer_id FROM ids) GROUP BY 1),
        freq AS (SELECT customer_id, count(DISTINCT t_dat) AS n_days FROM reco_tx
                 WHERE t_dat > DATE '{c}' - INTERVAL {int(a['frequency_window_days'])} DAY GROUP BY 1)
        SELECT ids.customer_id,
               coalesce(b.age_band, 'Unknown') AS age_band,
               h.customer_id IS NOT NULL AS has_history,
               date_diff('day', h.last_dat, DATE '{c}') AS days_since_last,
               coalesce(f.n_days, 0) AS n_days,
               CASE WHEN h.customer_id IS NULL THEN 'new'
                    WHEN date_diff('day', h.last_dat, DATE '{c}') > {int(a['recent_days'])} THEN 'lapsed'
                    WHEN coalesce(f.n_days, 0) >= {int(a['frequent_min_purchase_days'])} THEN 'active_frequent'
                    ELSE 'active_light' END AS activity_level
        FROM ids LEFT JOIN reco_cust_band b USING (customer_id)
                 LEFT JOIN hist h USING (customer_id) LEFT JOIN freq f USING (customer_id)"""
    )


def set_chunk(con: duckdb.DuckDBPyConnection, index: int = 0, count: int = 1) -> None:
    """reco_tgt = the slice of reco_targets scored now (hash chunking bounds memory on the full data)."""
    if not 0 <= index < count:
        raise ValueError("chunk index out of range")
    where = "" if count == 1 else f"WHERE hash(customer_id) % {int(count)} = {int(index)}"
    con.execute(f"CREATE OR REPLACE TEMP TABLE reco_tgt AS SELECT * FROM reco_targets {where}")


def catalogue_size(con: duckdb.DuckDBPyConnection, sources: Sources = DEFAULT_SOURCES) -> int:
    return int(con.execute(f"SELECT count(DISTINCT article_id) FROM {sources.articles}").fetchone()[0])


def fetch_truth(con, sources: Sources, start: date, end: date) -> dict[str, list[str]]:
    """Distinct articles each target customer bought in [start, end] (the validation week)."""
    rows = con.execute(
        f"""SELECT DISTINCT t.customer_id, x.article_id FROM {sources.transactions} x
        JOIN reco_targets t USING (customer_id)
        WHERE x.t_dat BETWEEN DATE '{iso(start)}' AND DATE '{iso(end)}'"""
    ).fetchall()
    out: dict[str, list[str]] = {}
    for cid, art in rows:
        out.setdefault(cid, []).append(art)
    return out


def fetch_history(con, sources: Sources, cutoff: date) -> dict[str, set[str]]:
    """Distinct articles each target customer bought on or before the cutoff (for the repurchase share)."""
    rows = con.execute(
        f"""SELECT DISTINCT t.customer_id, x.article_id FROM {sources.transactions} x
        JOIN reco_targets t USING (customer_id) WHERE x.t_dat <= DATE '{iso(cutoff)}'"""
    ).fetchall()
    out: dict[str, set[str]] = {}
    for cid, art in rows:
        out.setdefault(cid, set()).add(art)
    return out
