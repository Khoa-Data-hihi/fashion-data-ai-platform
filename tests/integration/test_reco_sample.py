"""Reco evaluation on the sample warehouse (synthetic data). Runs on a COPY of the DuckDB file, so the shared
warehouse is never written by the test. Aggregates only; no raw rows are printed."""
from __future__ import annotations

import shutil
from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest
from fdp_mcp.env import load_settings

from reco import evaluate as ev
from reco.baselines import Engine, serve
from reco.config import MODELS, load_config, timeline_dates
from reco.data import Sources
from reco.metrics import average_precision_at_k

pytestmark = pytest.mark.integration

SETTINGS = load_settings()
if not SETTINGS.duckdb_path.is_file():
    pytest.skip(f"warehouse not built: {SETTINGS.duckdb_path}", allow_module_level=True)

CFG = load_config()
TL = timeline_dates(CFG)


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    path = tmp_path_factory.mktemp("reco") / "sample_copy.duckdb"
    shutil.copy(SETTINGS.duckdb_path, path)
    c = duckdb.connect(str(path))
    ev.evaluate(c, CFG, TL["eval_cutoff_date"], TL["validation_start"], TL["validation_end"])
    yield c
    c.close()


def test_eval_table_shape_and_ranges(con):
    cols = [r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='reco' "
                                      "AND table_name='reco_eval' ORDER BY ordinal_position").fetchall()]
    assert cols == ["run_id", "model", "segment_type", "segment", "customers", "map_at_12", "recall_at_12",
                    "coverage", "repurchase_share", "evaluated_at", "cutoff_date", "validation_start", "validation_end"]
    rows = con.execute("SELECT model, segment_type, customers, map_at_12, recall_at_12, coverage, repurchase_share "
                       "FROM reco.reco_eval").fetchall()
    assert {r[0] for r in rows} == set(MODELS)
    assert {r[1] for r in rows} == {"overall", "age_band", "activity_level", "customer_type"}
    for _, _, n, m, rc, cv, rs in rows:
        assert n > 0 and 0 <= m <= 1 and 0 <= rc <= 1 and 0 <= cv <= 1 and (rs is None or 0 <= rs <= 1)
    run = con.execute("SELECT count(*) FROM reco.reco_runs WHERE kind='evaluation'").fetchone()[0]
    assert run == 1


def _overall(con, model):
    return con.execute("SELECT customers, map_at_12 FROM reco.reco_eval WHERE model=? AND segment_type='overall'",
                       [model]).fetchone()


def test_customers_are_those_with_a_validation_week_purchase(con):
    n = con.execute("SELECT count(DISTINCT customer_id) FROM silver.transactions "
                    "WHERE t_dat BETWEEN ? AND ?", [TL["validation_start"], TL["validation_end"]]).fetchone()[0]
    assert {_overall(con, m)[0] for m in MODELS} == {n}


def test_blend_vs_popularity_map(con):
    blend, pop = _overall(con, "blend")[1], _overall(con, "popularity")[1]
    # Finding, not a tuning target: the sample is synthetic. Reported in logs/reco/README; asserted as the
    # phase-5 acceptance criterion (blend >= popularity).
    assert blend >= pop, f"blend MAP@12 {blend:.4f} < popularity {pop:.4f}"


def _ap(pred, truth, k=12):
    """Independent AP@12 (plain loop, not reco.metrics)."""
    hits, s = 0, 0.0
    for i, p in enumerate(pred[:k], 1):
        if p in truth and p not in pred[: i - 1]:
            hits += 1
            s += hits / i
    return s / min(k, len(truth))


def test_independent_recomputation_on_50_customers(con):
    cutoff, vs, ve = TL["eval_cutoff_date"], TL["validation_start"], TL["validation_end"]
    tx = con.execute("SELECT t_dat, customer_id, article_id FROM silver.transactions").fetchdf()
    tx["t_dat"] = pd.to_datetime(tx["t_dat"]).dt.date
    train, val = tx[tx.t_dat <= cutoff], tx[(tx.t_dat >= vs) & (tx.t_dat <= ve)]
    truth = val.groupby("customer_id")["article_id"].agg(lambda s: set(s))
    sample = sorted(truth.index)[:50]
    # independent popularity: units in the 7 days up to the cutoff, ties by article id
    win = train[train.t_dat > cutoff - timedelta(days=CFG["popularity"]["window_days"])]
    counts = win.groupby("article_id").size().reset_index(name="n").sort_values(["n", "article_id"],
                                                                                 ascending=[False, True])
    pop_top = counts.article_id.tolist()[:12]
    # independent repurchase: sum of 0.5 ** (age / half_life) per (customer, article)
    r = CFG["repurchase"]
    tr = train[train.t_dat > cutoff - timedelta(days=r["lookback_days"])].copy()
    tr["w"] = tr.t_dat.map(lambda d: 0.5 ** ((cutoff - d).days / r["half_life_days"]))
    rep = tr.groupby(["customer_id", "article_id"])["w"].sum().reset_index()

    eng = Engine(con, CFG, cutoff)
    eng.prepare(sample)
    got: dict[str, dict[str, list[str]]] = {}
    for model in ("popularity", "repurchase"):
        eng.recommend(model)
        d: dict[str, list[str]] = {}
        for cid, art in con.execute("SELECT customer_id, article_id FROM reco_rec ORDER BY customer_id, rank").fetchall():
            d.setdefault(cid, []).append(art)
        got[model] = d
    for cid in sample:
        assert got["popularity"][cid] == pop_top
        mine = rep[rep.customer_id == cid].sort_values(["w", "article_id"], ascending=[False, True]).article_id.tolist()[:12]
        assert got["repurchase"].get(cid, []) == mine
    for model, indep in (("popularity", lambda c: pop_top), ("repurchase", lambda c: got["repurchase"].get(c, []))):
        a_indep = [_ap(indep(c), truth[c]) for c in sample]
        a_lib = [average_precision_at_k(got[model].get(c, []), truth[c]) for c in sample]
        assert a_indep == pytest.approx(a_lib)


def test_serving_run_idempotent_on_sample(con):
    as_of = TL["as_of_date"]
    res = serve(con, CFG, as_of, chunks=2)
    n_cust = con.execute("SELECT count(DISTINCT customer_id) FROM silver.transactions WHERE t_dat <= ?", [as_of]).fetchone()[0]
    assert res["customers"] == n_cust
    assert con.execute("SELECT max(rank), min(rank) FROM reco.reco_predictions").fetchone() == (12, 1)
    rows = con.execute("SELECT count(*) FROM reco.reco_predictions").fetchone()[0]
    serve(con, CFG, as_of, chunks=3)
    assert con.execute("SELECT count(*) FROM reco.reco_predictions").fetchone()[0] == rows
    assert con.execute("SELECT count(*) FROM reco.reco_predictions WHERE reason IS NULL OR article_id IS NULL").fetchone()[0] == 0
    assert con.execute("SELECT as_of_date FROM reco.reco_predictions LIMIT 1").fetchone()[0] == date.fromisoformat(str(as_of))
    assert Sources().transactions == "silver.transactions"


COMBOS = [(t, c) for t in (1, 2, 4, 8) for c in (1, 4, 8)]
REPEATS = 3


def _table_hash(con) -> str:
    return con.execute(
        "SELECT md5(string_agg(customer_id || '|' || rank || '|' || article_id || '|' || CAST(score AS VARCHAR) "
        "|| '|' || reason || '|' || model, ';' ORDER BY customer_id, rank)) FROM reco.reco_predictions").fetchone()[0]


def test_serving_is_byte_identical_across_threads_chunks_and_repeats(tmp_path):
    """Ranking must not depend on parallel float summation order: 4 thread counts x 3 chunk counts x 3 repeats."""
    path = tmp_path / "det_copy.duckdb"
    shutil.copy(SETTINGS.duckdb_path, path)
    c = duckdb.connect(str(path))
    try:
        hashes: set[str] = set()
        runs = 0
        for threads, chunks in COMBOS:
            for _ in range(REPEATS):
                c.execute(f"SET threads = {threads}")
                serve(c, CFG, TL["as_of_date"], chunks=chunks)
                hashes.add(_table_hash(c))
                runs += 1
        assert runs == len(COMBOS) * REPEATS
        assert len(hashes) == 1, f"{len(hashes)} distinct prediction tables over {runs} runs"
    finally:
        c.close()


def test_evaluation_map_identical_across_thread_counts(tmp_path):
    path = tmp_path / "det_eval_copy.duckdb"
    shutil.copy(SETTINGS.duckdb_path, path)
    c = duckdb.connect(str(path))
    try:
        results = []
        for threads in (1, 2, 4, 8):
            for _ in range(REPEATS):
                c.execute(f"SET threads = {threads}")
                ev.evaluate(c, CFG, TL["eval_cutoff_date"], TL["validation_start"], TL["validation_end"])
                results.append(c.execute(
                    "SELECT model, segment_type, segment, customers, map_at_12, recall_at_12, coverage, repurchase_share "
                    "FROM reco.reco_eval ORDER BY 1, 2, 3").fetchall())
        base = results[0]
        for other in results[1:]:
            assert len(other) == len(base)
            for x, y in zip(base, other):
                assert x[:4] == y[:4]
                for u, v in zip(x[4:], y[4:]):
                    assert (u is None and v is None) or round(u, 12) == round(v, 12)
    finally:
        c.close()
