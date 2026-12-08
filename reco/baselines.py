"""Five baselines and the serving CLI (`uv run python -m reco.baselines`).

popularity, age_band_popularity, repurchase, bought_together, and `blend` (weighted reciprocal-rank fusion).
The engine works on a DuckDB connection after `data.prepare`; all ranking is set-based SQL.
"""
from __future__ import annotations

import argparse
import os
import time
from datetime import date
from typing import Any

import duckdb

from . import candidates as cand
from . import data
from .config import BLEND_SOURCES, MODELS, load_config, timeline_dates
from .data import DEFAULT_SOURCES, Sources, iso


class Engine:
    """Recommend top-K lists for the customers of the current chunk. Output temp table: `reco_rec`
    (customer_id, rank, article_id, score, reason, model)."""

    def __init__(self, con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], cutoff: date,
                 sources: Sources = DEFAULT_SOURCES) -> None:
        self.con, self.cfg, self.cutoff, self.sources = con, cfg, cutoff, sources
        self.k = int(cfg["k"])
        self._built: set[str] = set()

    def prepare(self, targets=None) -> None:
        data.prepare(self.con, self.cfg, self.cutoff, targets, self.sources)
        cand.build_static(self.con, self.cfg, self.cutoff)
        self.set_chunk(0, 1)

    def set_chunk(self, index: int = 0, count: int = 1) -> None:
        data.set_chunk(self.con, index, count)
        self._built.clear()

    def _pool(self, name: str) -> int:
        return int(self.cfg[name]["pool_size"])

    def _ensure(self, name: str) -> str:
        if name not in self._built:
            if name == "popularity":
                cand.build_popularity(self.con, self._pool(name))
            elif name == "age_band_popularity":
                cand.build_age_band_popularity(self.con, self._pool(name))
            elif name == "repurchase":
                cand.build_repurchase(self.con, self.cfg, self.cutoff, self._pool(name))
            elif name == "bought_together":
                cand.build_bought_together(self.con, self.cfg, self.cutoff, self._pool(name))
            else:
                raise ValueError(f"unknown baseline {name!r}")
            self._built.add(name)
        return f"reco_cand_{name}"

    def recommend(self, model: str) -> str:
        """Materialise top-K recommendations of `model` for the current chunk into `reco_rec`."""
        if model not in MODELS:
            raise ValueError(f"unknown model {model!r}; choose from {MODELS}")
        if model == "blend":
            self._blend()
        else:
            table = self._ensure(model)
            self.con.execute(
                f"""CREATE OR REPLACE TEMP TABLE reco_rec AS
                SELECT customer_id, rank::INTEGER AS rank, article_id, score, '{model}' AS reason, '{model}' AS model
                FROM {table} WHERE rank <= {self.k}"""
            )
        return "reco_rec"

    def _blend(self) -> None:
        bl = self.cfg["blend"]
        rrf = float(bl["rrf_k"])
        parts = []
        for prio, name in enumerate(BLEND_SOURCES):
            w = float(bl["weights"][name])
            if w <= 0:
                continue
            parts.append(
                f"SELECT customer_id, article_id, '{name}' AS src, {prio} AS prio, CAST({w} / ({rrf} + rank) AS {cand.FIXED}) AS contrib "
                f"FROM {self._ensure(name)}"
            )
        union = " UNION ALL ".join(parts)
        self._ensure("age_band_popularity")
        self.con.execute(
            f"""CREATE OR REPLACE TEMP TABLE reco_rec AS
            WITH warm AS (
                SELECT u.customer_id, u.article_id, round(sum(u.contrib), {cand.SCORE_DP}) AS score,
                       arg_max(u.src, {{'c': u.contrib, 'p': -u.prio}}) AS reason
                FROM ({union}) u JOIN reco_tgt t USING (customer_id) WHERE t.has_history GROUP BY 1, 2),
            warm_r AS (
                SELECT customer_id, article_id, score::DOUBLE AS score, reason,
                       row_number() OVER (PARTITION BY customer_id ORDER BY score DESC, article_id) AS rank
                FROM warm QUALIFY rank <= {self.k}),
            cold AS (
                SELECT t.customer_id, p.article_id, p.score, p.rank,
                       CASE WHEN t.age_band = 'Unknown' THEN 'popularity' ELSE 'age_band_popularity' END AS reason
                FROM reco_tgt t JOIN reco_cand_age_band_popularity p USING (customer_id)
                WHERE NOT t.has_history AND p.rank <= {self.k})
            SELECT customer_id, rank::INTEGER AS rank, article_id, score, reason, 'blend' AS model FROM warm_r
            UNION ALL
            SELECT customer_id, rank::INTEGER, article_id, score, reason, 'blend' FROM cold"""
        )


def serve(con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], as_of: date, sources: Sources = DEFAULT_SOURCES,
          chunks: int | None = None) -> dict[str, Any]:
    """Serving run: train on data <= as_of, write top-K blend predictions for every customer that ever purchased."""
    from . import store

    store.ensure_schema(con)
    n_chunks = int(chunks or cfg["serving"]["chunks"])
    eng = Engine(con, cfg, as_of, sources)
    t0 = time.perf_counter()
    eng.prepare(None)
    t_prep = time.perf_counter() - t0
    run_id = store.serving_run_id(as_of)
    con.execute("BEGIN")
    try:
        store.clear_predictions(con, as_of, "blend")
        for i in range(n_chunks):
            eng.set_chunk(i, n_chunks)
            eng.recommend("blend")
            store.insert_predictions(con, as_of)
        store.upsert_run(con, run_id, "serving", as_of, as_of, cfg)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    stats = con.execute(
        "SELECT count(*), count(DISTINCT customer_id), count(DISTINCT article_id) FROM reco.reco_predictions "
        f"WHERE as_of_date = DATE '{iso(as_of)}' AND model = 'blend'"
    ).fetchone()
    reasons = con.execute(
        "SELECT reason, count(*) FROM reco.reco_predictions "
        f"WHERE as_of_date = DATE '{iso(as_of)}' AND model = 'blend' GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    return {"run_id": run_id, "rows": stats[0], "customers": stats[1], "distinct_articles": stats[2],
            "reasons": dict(reasons), "seconds": round(time.perf_counter() - t0, 2), "prepare_seconds": round(t_prep, 2)}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Serving run: top-12 blend predictions for every customer.")
    ap.add_argument("--target", choices=["sample", "full"], help="overrides FDP_TARGET")
    ap.add_argument("--as-of", help="train on data <= this date (default: config timeline.as_of_date)")
    ap.add_argument("--chunks", type=int, help="hash chunks (default: config serving.chunks)")
    args = ap.parse_args(argv)
    if args.target:
        os.environ["FDP_TARGET"] = args.target
    from fdp_mcp.env import load_settings

    settings = load_settings()
    cfg = load_config()
    as_of = date.fromisoformat(args.as_of) if args.as_of else timeline_dates(cfg)["as_of_date"]
    con = duckdb.connect(str(settings.duckdb_path))
    try:
        res = serve(con, cfg, as_of, chunks=args.chunks)
    finally:
        con.close()
    print(f"[reco.baselines] target={settings.target} as_of={as_of} " + " ".join(f"{k}={v}" for k, v in res.items()))


if __name__ == "__main__":
    main()
