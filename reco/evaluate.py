"""Evaluation run (`uv run python -m reco.evaluate`): train <= cutoff, score the validation week.

Customers evaluated = those with >= 1 purchase in the validation week. For every model we compute MAP@12,
recall@12, coverage and repurchase share overall and per segment (age_band, activity_level, customer_type),
and write `reco.reco_eval` (idempotent per run_id). Aggregates only are printed.
"""
from __future__ import annotations

import argparse
import os
import time
from datetime import date, datetime
from typing import Any

import duckdb

from . import data, store
from .baselines import Engine
from .config import MODELS, load_config, timeline_dates
from .data import DEFAULT_SOURCES, Sources
from .metrics import (
    K,
    average_precision_at_k,
    coverage,
    recall_at_k,
    repurchase_share,
)

SEGMENT_TYPES = ("age_band", "activity_level", "customer_type")


def _segments(con) -> dict[str, dict[str, str]]:
    """customer_id -> {segment_type: value} for every target customer."""
    out: dict[str, dict[str, str]] = {}
    for cid, band, act, has_hist in con.execute(
        "SELECT customer_id, age_band, activity_level, has_history FROM reco_targets"
    ).fetchall():
        out[cid] = {"age_band": band, "activity_level": act, "customer_type": "existing" if has_hist else "new"}
    return out


def score_model(preds: dict[str, list[str]], truth: dict[str, list[str]], history: dict[str, set[str]],
                seg: dict[str, dict[str, str]], catalogue: int) -> list[dict[str, Any]]:
    """Metric rows (overall + each segment) for one model's predictions."""
    ap = {c: average_precision_at_k(preds.get(c, ()), t, K) for c, t in truth.items()}
    rc = {c: recall_at_k(preds.get(c, ()), t, K) for c, t in truth.items()}
    groups: dict[tuple[str, str], list[str]] = {("overall", "(All)"): list(truth)}
    for c in truth:
        for st in SEGMENT_TYPES:
            groups.setdefault((st, seg[c][st]), []).append(c)
    rows = []
    for (st, sv), ids in sorted(groups.items()):
        p = {c: preds[c] for c in ids if c in preds}
        aps = [ap[c] for c in ids if ap[c] is not None]
        rcs = [rc[c] for c in ids if rc[c] is not None]
        rows.append({
            "segment_type": st, "segment": sv, "customers": len(ids),
            "map_at_12": sum(aps) / len(aps) if aps else None,
            "recall_at_12": sum(rcs) / len(rcs) if rcs else None,
            "coverage": coverage(p, catalogue, K),
            "repurchase_share": repurchase_share(p, history, K),
        })
    return rows


def evaluate(con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], cutoff: date, val_start: date, val_end: date,
             sources: Sources = DEFAULT_SOURCES, models: tuple[str, ...] = MODELS) -> dict[str, Any]:
    store.ensure_schema(con)
    t0 = time.perf_counter()
    eng = Engine(con, cfg, cutoff, sources)
    eng.prepare((val_start, val_end))
    t_prep = time.perf_counter() - t0
    truth = data.fetch_truth(con, sources, val_start, val_end)
    history = data.fetch_history(con, sources, cutoff)
    seg = _segments(con)
    catalogue = data.catalogue_size(con, sources)
    run_id = store.eval_run_id(cutoff, val_end)
    now = datetime.now()
    all_rows: list[tuple] = []
    timings: dict[str, float] = {}
    for model in models:
        t1 = time.perf_counter()
        eng.recommend(model)
        preds: dict[str, list[str]] = {}
        for cid, art in con.execute("SELECT customer_id, article_id FROM reco_rec ORDER BY customer_id, rank").fetchall():
            preds.setdefault(cid, []).append(art)
        for r in score_model(preds, truth, history, seg, catalogue):
            all_rows.append((run_id, model, r["segment_type"], r["segment"], r["customers"], r["map_at_12"],
                             r["recall_at_12"], r["coverage"], r["repurchase_share"], now, cutoff, val_start, val_end))
        timings[model] = round(time.perf_counter() - t1, 2)
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM reco.reco_eval WHERE run_id = ?", [run_id])
        con.executemany("INSERT INTO reco.reco_eval VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", all_rows)
        store.upsert_run(con, run_id, "evaluation", val_end, cutoff, cfg)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"run_id": run_id, "customers": len(truth), "rows": len(all_rows), "catalogue": catalogue,
            "prepare_seconds": round(t_prep, 2), "model_seconds": timings,
            "seconds": round(time.perf_counter() - t0, 2)}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Evaluate the baselines on the validation week (MAP@12).")
    ap.add_argument("--target", choices=["sample", "full"], help="overrides FDP_TARGET")
    ap.add_argument("--cutoff"), ap.add_argument("--val-start"), ap.add_argument("--val-end")
    args = ap.parse_args(argv)
    if args.target:
        os.environ["FDP_TARGET"] = args.target
    from fdp_mcp.env import load_settings

    settings = load_settings()
    cfg = load_config()
    tl = timeline_dates(cfg)
    cutoff = date.fromisoformat(args.cutoff) if args.cutoff else tl["eval_cutoff_date"]
    vs = date.fromisoformat(args.val_start) if args.val_start else tl["validation_start"]
    ve = date.fromisoformat(args.val_end) if args.val_end else tl["validation_end"]
    con = duckdb.connect(str(settings.duckdb_path))
    try:
        res = evaluate(con, cfg, cutoff, vs, ve)
        rows = con.execute(
            "SELECT model, segment_type, segment, customers, map_at_12, recall_at_12, coverage, repurchase_share "
            "FROM reco.reco_eval WHERE run_id = ? ORDER BY segment_type, segment, model", [res["run_id"]]
        ).fetchall()
    finally:
        con.close()
    print(f"[reco.evaluate] target={settings.target} " + " ".join(f"{k}={v}" for k, v in res.items()))
    print("model | segment_type | segment | customers | MAP@12 | recall@12 | coverage | repurchase_share")
    for m, st, sv, n, a, r, cv, rs in rows:
        f = lambda x: "-" if x is None else f"{x:.4f}"
        print(f"{m} | {st} | {sv} | {n} | {f(a)} | {f(r)} | {f(cv)} | {f(rs)}")


if __name__ == "__main__":
    main()
