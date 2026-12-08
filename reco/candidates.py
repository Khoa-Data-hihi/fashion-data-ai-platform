"""Set-based candidate generation (DuckDB SQL). Each builder creates a temp table
`reco_cand_<model>(customer_id, article_id, rank, score)` for the customers in `reco_tgt`, ranks 1..pool,
deterministic (ties broken by article_id). Scores are summed as fixed-point DECIMALs (exact, so the result does not
depend on the parallel summation order) and rounded to 9 decimals BEFORE ranking; see `FIXED`/`SCORE_DP`. Static tables (popularity, co-occurrence) are built once per cutoff.
Everything reads `reco_tx`, which holds only transactions <= the cutoff.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import duckdb

from .data import iso

SCORE_DP = 9          # published scores and rank comparisons use 9 decimals: float noise (~1e-16) never changes a rank
FIXED = "DECIMAL(24, 15)"  # per-term fixed point: a SUM of these is exact and independent of summation order


def build_static(con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], cutoff: date) -> None:
    """Global popularity, age-band popularity and the item-item co-occurrence matrix."""
    c = iso(cutoff)
    p, b, bt = cfg["popularity"], cfg["age_band_popularity"], cfg["bought_together"]
    pw, bw = int(p["window_days"]), int(b["window_days"])
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_pop_global AS
        SELECT article_id, row_number() OVER (ORDER BY n DESC, article_id) AS rank, n::DOUBLE AS score
        FROM (SELECT article_id, count(*) AS n FROM reco_tx
              WHERE t_dat > DATE '{c}' - INTERVAL {pw} DAY GROUP BY 1)
        QUALIFY rank <= {int(p['pool_size'])}"""
    )
    # age band: universe = global top pool plus each band's own purchased articles in the window;
    # rank by (band units, global units, article_id). 'Unknown' band uses global units only.
    pool_b = int(b["pool_size"])
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_pop_band AS
        WITH win AS (SELECT x.article_id, coalesce(cb.age_band, 'Unknown') AS age_band
                     FROM reco_tx x LEFT JOIN reco_cust_band cb USING (customer_id)
                     WHERE x.t_dat > DATE '{c}' - INTERVAL {bw} DAY),
        g AS (SELECT article_id, count(*) AS g_n FROM win GROUP BY 1),
        bands AS (SELECT DISTINCT age_band FROM reco_targets),
        bn AS (SELECT age_band, article_id, count(*) AS b_n FROM win GROUP BY 1, 2),
        top_g AS (SELECT article_id FROM g ORDER BY g_n DESC, article_id LIMIT {pool_b}),
        uni AS (SELECT age_band, article_id FROM bn WHERE age_band IN (SELECT age_band FROM bands)
                UNION SELECT bands.age_band, top_g.article_id FROM bands CROSS JOIN top_g),
        sc AS (SELECT u.age_band, u.article_id,
                      CASE WHEN u.age_band = 'Unknown' THEN 0 ELSE coalesce(bn.b_n, 0) END AS b_n, g.g_n
               FROM uni u JOIN g USING (article_id) LEFT JOIN bn USING (age_band, article_id))
        SELECT age_band, article_id,
               row_number() OVER (PARTITION BY age_band ORDER BY b_n DESC, g_n DESC, article_id) AS rank,
               (b_n * 1000000 + g_n)::DOUBLE AS score
        FROM sc QUALIFY rank <= {pool_b}"""
    )
    w, lb = int(bt["pair_window_days"]), int(bt["cooccurrence_lookback_days"])
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cooc AS
        WITH d AS (SELECT DISTINCT customer_id, article_id, t_dat FROM reco_tx
                   WHERE t_dat > DATE '{c}' - INTERVAL {lb} DAY),
        cnt AS (SELECT article_id, count(DISTINCT customer_id) AS n FROM d GROUP BY 1),
        pairs AS (SELECT x.article_id AS a, y.article_id AS b, count(DISTINCT x.customer_id) AS shared
                  FROM d x JOIN d y ON x.customer_id = y.customer_id AND x.article_id <> y.article_id
                       AND abs(date_diff('day', x.t_dat, y.t_dat)) <= {w}
                  GROUP BY 1, 2 HAVING count(DISTINCT x.customer_id) >= {int(bt['min_pair_customers'])}),
        sim AS (SELECT a, b, shared / sqrt(ca.n * cb.n) AS sim
                FROM pairs JOIN cnt ca ON ca.article_id = a JOIN cnt cb ON cb.article_id = b)
        SELECT a, b, sim FROM sim
        QUALIFY row_number() OVER (PARTITION BY a ORDER BY round(sim, {SCORE_DP}) DESC, b) <= {int(bt['neighbours_per_article'])}"""
    )


def build_popularity(con: duckdb.DuckDBPyConnection, pool: int) -> None:
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cand_popularity AS
        SELECT t.customer_id, p.article_id, p.rank, p.score
        FROM reco_tgt t CROSS JOIN reco_pop_global p WHERE p.rank <= {int(pool)}"""
    )


def build_age_band_popularity(con: duckdb.DuckDBPyConnection, pool: int) -> None:
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cand_age_band_popularity AS
        SELECT t.customer_id, p.article_id, p.rank, p.score
        FROM reco_tgt t JOIN reco_pop_band p USING (age_band) WHERE p.rank <= {int(pool)}"""
    )


def build_repurchase(con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], cutoff: date, pool: int) -> None:
    c = iso(cutoff)
    r = cfg["repurchase"]
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cand_repurchase AS
        SELECT customer_id, article_id,
               row_number() OVER (PARTITION BY customer_id ORDER BY score DESC, article_id) AS rank, score::DOUBLE AS score
        FROM (SELECT x.customer_id, x.article_id,
                     round(sum(CAST(exp(-ln(2) * date_diff('day', x.t_dat, DATE '{c}') / {float(r['half_life_days'])}) AS {FIXED})),
                           {SCORE_DP}) AS score
              FROM reco_tx x JOIN reco_tgt t USING (customer_id)
              WHERE x.t_dat > DATE '{c}' - INTERVAL {int(r['lookback_days'])} DAY
              GROUP BY 1, 2)
        QUALIFY rank <= {int(pool)}"""
    )


def build_bought_together(con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], cutoff: date, pool: int) -> None:
    c = iso(cutoff)
    bt = cfg["bought_together"]
    excl = ("LEFT JOIN (SELECT DISTINCT x.customer_id, x.article_id FROM reco_tx x JOIN reco_tgt t USING (customer_id)) own "
            "USING (customer_id, article_id) WHERE own.article_id IS NULL") if bt["exclude_already_bought"] else ""
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE reco_cand_bought_together AS
        WITH seeds AS (
            SELECT x.customer_id, x.article_id, max(x.t_dat) AS last_dat FROM reco_tx x
            JOIN reco_tgt t USING (customer_id)
            WHERE x.t_dat > DATE '{c}' - INTERVAL {int(bt['seed_days'])} DAY GROUP BY 1, 2),
        sc AS (
            SELECT s.customer_id, o.b AS article_id,
                   round(sum(CAST(o.sim * exp(-ln(2) * date_diff('day', s.last_dat, DATE '{c}') / {float(bt['seed_half_life_days'])}) AS {FIXED})),
                         {SCORE_DP}) AS score
            FROM seeds s JOIN reco_cooc o ON o.a = s.article_id GROUP BY 1, 2)
        SELECT customer_id, article_id,
               row_number() OVER (PARTITION BY customer_id ORDER BY score DESC, article_id) AS rank, score::DOUBLE AS score
        FROM sc {excl}
        QUALIFY rank <= {int(pool)}"""
    )
