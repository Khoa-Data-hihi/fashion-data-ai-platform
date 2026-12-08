"""Unit tests for the reco engine on a tiny hand-made history (no real warehouse).

Layout (cutoff D = 2020-09-15, ages in days before D; popularity window = ages 0..6):
  p1,p2,p3 (25-34): A1 age 1 (all three), A2 age 2 (p1,p2), A3 age 3 (p1); p1 also A4 x5 at age 10
  q1,q2 (<25): A5 age 2
  c1 (25-34): A7 ages 8 and 10, A6 age 9, A8 age 100, A9 x3 at age 60
  c2 (25-34): A11 age 8;  u1,u2: A11 + A12 same day, age 20;  u3: A11 + A13, age 25;  u4,u5: A11 age 30, A14 age 80
  c4 (<25) and c5 (Unknown band): no purchases (cold start)
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import duckdb
import pytest

from reco import evaluate as ev
from reco import store
from reco.baselines import Engine, serve
from reco.config import load_config
from reco.data import Sources

D = date(2020, 9, 15)


def a(n: int) -> str:
    return f"01000000{n:02d}"  # article ids are text with a leading zero


def buy(cust: str, art: int, age: int, n: int = 1):
    return [(D - timedelta(days=age), cust, a(art), 1.0, 1)] * n


BASE_TX = [
    *buy("p1", 1, 1), *buy("p2", 1, 1), *buy("p3", 1, 1),
    *buy("p1", 2, 2), *buy("p2", 2, 2), *buy("p1", 3, 3), *buy("p1", 4, 10, 5),
    *buy("q1", 5, 2), *buy("q2", 5, 2),
    *buy("c1", 7, 8), *buy("c1", 7, 10), *buy("c1", 6, 9), *buy("c1", 8, 100), *buy("c1", 9, 60, 3),
    *buy("c2", 11, 8),
    *buy("u1", 11, 20), *buy("u1", 12, 20), *buy("u2", 11, 20), *buy("u2", 12, 20),
    *buy("u3", 11, 25), *buy("u3", 13, 25),
    *buy("u4", 11, 30), *buy("u4", 14, 80), *buy("u5", 11, 30), *buy("u5", 14, 80),
]
BANDS = {"p1": "25-34", "p2": "25-34", "p3": "25-34", "q1": "<25", "q2": "<25", "c1": "25-34", "c2": "25-34",
         "u1": "25-34", "u2": "25-34", "u3": "25-34", "u4": "25-34", "u5": "25-34", "c4": "<25", "c5": None,
         "late": "<25"}
TARGETS = ["c1", "c2", "p1", "q1", "c4", "c5", "u1"]


def make_con(extra_tx=()):
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA silver; CREATE SCHEMA gold")
    con.execute("CREATE TABLE silver.transactions (t_dat DATE, customer_id VARCHAR, article_id VARCHAR, "
                "price DOUBLE, sales_channel_id INTEGER)")
    con.executemany("INSERT INTO silver.transactions VALUES (?,?,?,?,?)", [*BASE_TX, *extra_tx])
    con.execute("CREATE TABLE gold.dim_customer (customer_id VARCHAR, age_band VARCHAR)")
    con.executemany("INSERT INTO gold.dim_customer VALUES (?,?)", list(BANDS.items()))
    con.execute("CREATE TABLE silver.articles (article_id VARCHAR)")
    con.executemany("INSERT INTO silver.articles VALUES (?)", [(a(i),) for i in range(1, 21)])
    return con


def cfg_for(weights=None, **over):
    cfg = load_config()
    cfg["k"] = 3
    for name in ("popularity", "age_band_popularity", "repurchase", "bought_together"):
        cfg[name]["pool_size"] = 5
    cfg["blend"]["rrf_k"] = 10
    cfg["blend"]["weights"] = weights or {"repurchase": 2.0, "bought_together": 0.0,
                                          "age_band_popularity": 0.0, "popularity": 1.0}
    for section, vals in over.items():
        cfg[section].update(vals)
    return cfg


def recs(con, cfg, model, targets=TARGETS, cutoff=D):
    eng = Engine(con, cfg, cutoff)
    eng.prepare(targets)
    eng.recommend(model)
    rows = con.execute("SELECT customer_id, rank, article_id, score, reason, model FROM reco_rec "
                       "ORDER BY customer_id, rank").fetchall()
    out: dict[str, list] = {}
    for cid, rank, art, score, reason, _ in rows:
        out.setdefault(cid, []).append((rank, art, score, reason))
    return out


def items(r, cid):
    return [x[1] for x in r.get(cid, [])]


def test_popularity_top_k_is_global_units_with_article_tiebreak():
    r = recs(make_con(), cfg_for(), "popularity")
    # window units: A1=3, A2=2, A5=2 (tie -> smaller article id first), A3=1; A4 is outside the window
    assert items(r, "c1") == [a(1), a(2), a(5)]
    assert [x[2] for x in r["c1"]] == [3.0, 2.0, 2.0]
    assert items(r, "c4") == items(r, "c1")  # same list for everyone, cold start included
    assert {x[3] for v in r.values() for x in v} == {"popularity"}


def test_age_band_popularity_prefers_own_band_then_global_fill():
    r = recs(make_con(), cfg_for(), "age_band_popularity")
    assert items(r, "p1") == [a(1), a(2), a(3)]          # 25-34 window units 3,2,1
    assert items(r, "q1") == [a(5), a(1), a(2)]          # <25: A5 first (2 units), then global fill by units
    assert items(r, "c5") == [a(1), a(2), a(5)]          # Unknown band = global popularity


def test_repurchase_ranks_by_recency_weighted_frequency():
    r = recs(make_con(), cfg_for(), "repurchase")
    # half-life 60: A7 = 2^(-8/60)+2^(-10/60)=1.8026 ; A9 = 3*2^(-60/60)=1.5 (old but frequent beats recent single)
    # A6 = 2^(-9/60)=0.9013 ; A8 = 2^(-100/60)=0.3150  -> top 3 = A7, A9, A6
    assert items(r, "c1") == [a(7), a(9), a(6)]
    assert r["c1"][0][2] == pytest.approx(2 ** (-8 / 60) + 2 ** (-10 / 60))
    assert r["c1"][1][2] == pytest.approx(1.5)
    assert "c4" not in r and "c5" not in r                # no history -> no repurchase candidates


def test_bought_together_extends_recent_articles_with_cooccurring_ones():
    r = recs(make_con(), cfg_for(), "bought_together")
    # c2's seed A11 (age 8). Pair (A11,A12): shared customers u1,u2 = 2 (kept). (A11,A13): 1 customer (dropped,
    # min_pair_customers=2). (A11,A14): u4,u5 but 50 days apart > 14-day window (not a pair).
    # sim = 2 / sqrt(n(A11)=6 * n(A12)=2) ; seed weight 2^(-8/30)
    assert items(r, "c2") == [a(12)]
    assert r["c2"][0][2] == pytest.approx(2 / math.sqrt(6 * 2) * 2 ** (-8 / 30))


def test_bought_together_excludes_already_bought_unless_configured():
    r = recs(make_con(), cfg_for(), "bought_together")
    assert "u1" not in r        # u1 already owns A11 and A12, the only neighbours
    r2 = recs(make_con(), cfg_for(bought_together={"exclude_already_bought": False}), "bought_together")
    assert sorted(items(r2, "u1")) == [a(11), a(12)]


def test_blend_is_weighted_reciprocal_rank_fusion_with_reasons():
    r = recs(make_con(), cfg_for(), "blend")
    # p1 repurchase: A4=5*2^(-10/60)=4.45, A1=.989, A2=.977, A3=.966 -> ranks 1..4 ; popularity: A1, A2, A5
    # weights repurchase 2, popularity 1, rrf_k 10:
    # A1 = 2/(10+2) + 1/(10+1) = 0.257576 (repurchase contributes most) ; A2 = 2/13 + 1/12 = 0.237179
    # popularity pool (5) holds A1,A2,A5,A3 (ranks 1-4): A3 = 2/14 (repurchase rank 4) + 1/14 (popularity rank 4)
    # = 0.214286 ; A4 = 2/11 = 0.181818 (repurchase only) ; A5 = 1/13 = 0.076923 -> top 3 = A1, A2, A3
    assert items(r, "p1") == [a(1), a(2), a(3)]
    assert [round(x[2], 6) for x in r["p1"]] == [0.257576, 0.237179, 0.214286]
    assert [x[3] for x in r["p1"]] == ["repurchase"] * 3
    # a customer whose own history is thin still gets popularity-reasoned items
    assert "popularity" in {x[3] for x in r["c2"]}


def test_blend_reason_is_the_largest_contributor():
    cfg = cfg_for(weights={"repurchase": 0.1, "bought_together": 0.0, "age_band_popularity": 0.0, "popularity": 5.0})
    r = recs(make_con(), cfg, "blend")
    assert r["p1"][0][3] == "popularity" and r["p1"][0][1] == a(1)


def test_cold_start_gets_age_band_then_global_popularity():
    r = recs(make_con(), cfg_for(), "blend")
    assert items(r, "c4") == [a(5), a(1), a(2)] and {x[3] for x in r["c4"]} == {"age_band_popularity"}
    assert items(r, "c5") == [a(1), a(2), a(5)] and {x[3] for x in r["c5"]} == {"popularity"}


def test_blend_is_deterministic_and_chunk_invariant():
    cfg = cfg_for()
    first = recs(make_con(), cfg, "blend")
    assert first == recs(make_con(), cfg, "blend")
    con = make_con()
    eng = Engine(con, cfg, D)
    eng.prepare(TARGETS)
    merged: dict[str, list] = {}
    for i in range(3):
        eng.set_chunk(i, 3)
        eng.recommend("blend")
        for cid, rank, art, score, reason in con.execute(
                "SELECT customer_id, rank, article_id, score, reason FROM reco_rec ORDER BY customer_id, rank").fetchall():
            merged.setdefault(cid, []).append((rank, art, score, reason))
    assert merged == first


def test_no_leakage_from_purchases_after_the_cutoff():
    post = D + timedelta(days=3)
    extra = [(post, f"leak{i}", a(9), 1.0, 1) for i in range(20)] + [(post, "c1", a(12), 1.0, 1)] \
        + [(post, p, a(15), 1.0, 1) for p in ("p1", "p2", "p3", "q1", "q2")] + [(post, "late", a(15), 1.0, 1)]
    clean, dirty = make_con(), make_con(extra)
    for model in ("popularity", "age_band_popularity", "repurchase", "bought_together", "blend"):
        assert recs(clean, cfg_for(), model) == recs(dirty, cfg_for(), model), model
    # a customer whose first purchase is after the cutoff is cold start
    r = recs(dirty, cfg_for(), "blend", targets=["late", "c1"])
    assert {x[3] for x in r["late"]} == {"age_band_popularity"} and a(15) not in items(r, "late")


def test_activity_levels_and_customer_type():
    con = make_con()
    eng = Engine(con, cfg_for(activity={"recent_days": 90, "frequency_window_days": 365, "frequent_min_purchase_days": 3}), D)
    eng.prepare(TARGETS)
    lv = dict(con.execute("SELECT customer_id, activity_level FROM reco_targets").fetchall())
    # c1: last purchase age 8, distinct purchase days {8,9,10,60,100} = 5 >= 3 -> active_frequent
    # c2: one purchase day -> active_light ; p1: days {1,2,3,10} = 4 -> active_frequent ; c4/c5: new
    assert lv["c1"] == "active_frequent" and lv["c2"] == "active_light" and lv["p1"] == "active_frequent"
    assert lv["c4"] == "new" and lv["c5"] == "new"
    eng2 = Engine(con, cfg_for(activity={"recent_days": 5}), D)
    eng2.prepare(["c2"])
    assert con.execute("SELECT activity_level FROM reco_targets").fetchone()[0] == "lapsed"


def test_output_table_schemas_and_idempotent_serving():
    con = make_con()
    cfg = cfg_for()
    res = serve(con, cfg, D, chunks=3)
    cols = lambda t: [r[0] for r in con.execute(
        f"SELECT column_name FROM information_schema.columns WHERE table_schema='reco' AND table_name='{t}' "
        "ORDER BY ordinal_position").fetchall()]
    assert cols("reco_predictions") == ["customer_id", "rank", "article_id", "score", "reason", "model", "as_of_date"]
    assert cols("reco_eval") == ["run_id", "model", "segment_type", "segment", "customers", "map_at_12", "recall_at_12",
                                 "coverage", "repurchase_share", "evaluated_at", "cutoff_date", "validation_start",
                                 "validation_end"]
    assert cols("reco_runs") == ["run_id", "kind", "as_of_date", "cutoff_date", "params_json", "created_at",
                                 "code_version"]
    # everyone with a purchase <= cutoff (no cold starts in serving): 12 customers, at most k rows each
    assert res["customers"] == 12 and res["rows"] <= 12 * 3
    before = con.execute("SELECT * FROM reco.reco_predictions ORDER BY ALL").fetchall()
    serve(con, cfg, D, chunks=1)       # chunking must not change anything, and re-running replaces the rows
    assert con.execute("SELECT * FROM reco.reco_predictions ORDER BY ALL").fetchall() == before
    assert con.execute("SELECT count(*) FROM reco.reco_runs WHERE run_id = 'serving_2020-09-15'").fetchone()[0] == 1
    assert con.execute("SELECT count(DISTINCT (customer_id, rank)) = count(*) FROM reco.reco_predictions").fetchone()[0]


def test_evaluate_writes_idempotent_rows_and_matches_hand_value():
    # validation week 09-16..09-22: c1 buys A7 (its top repurchase), late (new) buys A5, p1 buys A3
    val = [(D + timedelta(days=2), "c1", a(7), 1.0, 1), (D + timedelta(days=3), "late", a(5), 1.0, 1),
           (D + timedelta(days=4), "p1", a(3), 1.0, 1)]
    con = make_con(val)
    cfg = cfg_for()
    res = ev.evaluate(con, cfg, D, D + timedelta(days=1), D + timedelta(days=7))
    assert res["customers"] == 3
    rows = con.execute("SELECT model, segment_type, segment, customers, map_at_12, recall_at_12, coverage, "
                       "repurchase_share FROM reco.reco_eval").fetchall()
    n = len(rows)
    assert n > 0 and {r[0] for r in rows} == {"popularity", "age_band_popularity", "repurchase", "bought_together", "blend"}
    for r in rows:
        assert 0 <= r[4] <= 1 and 0 <= r[5] <= 1 and 0 <= r[6] <= 1
    by = {(r[0], r[1], r[2]): r for r in rows}
    # repurchase, c1: A7 is rank 1 -> AP 1 ; p1: truth A3 is rank 4 of repurchase (cut at k=3) -> 0 ; late: no recs -> 0
    assert by[("repurchase", "overall", "(All)")][4] == pytest.approx(1 / 3)
    # blend for the new customer 'late' (<25, cold start) is the age-band list [A5, A1, A2] -> AP 1
    assert by[("blend", "customer_type", "new")][4] == pytest.approx(1.0)
    assert by[("blend", "customer_type", "new")][3] == 1
    ev.evaluate(con, cfg, D, D + timedelta(days=1), D + timedelta(days=7))
    assert con.execute("SELECT count(*) FROM reco.reco_eval").fetchone()[0] == n
    assert con.execute("SELECT count(*) FROM reco.reco_runs WHERE kind='evaluation'").fetchone()[0] == 1


def test_score_model_agrees_with_metric_functions():
    from reco.metrics import map_at_k
    preds = {"x": ["a", "b"], "y": ["z"]}
    truth = {"x": ["b"], "y": ["q"], "w": ["a"]}
    seg = {c: {"age_band": "g", "activity_level": "active_light", "customer_type": "existing"} for c in truth}
    rows = ev.score_model(preds, truth, {}, seg, catalogue=10)
    overall = next(r for r in rows if r["segment_type"] == "overall")
    assert overall["map_at_12"] == pytest.approx(map_at_k(preds, truth))   # (0.5 + 0 + 0) / 3
    assert overall["coverage"] == pytest.approx(3 / 10) and overall["repurchase_share"] == 0.0


def test_sources_reject_unsafe_names():
    with pytest.raises(ValueError):
        Sources(transactions="silver.transactions; drop table x")


def test_store_helpers_are_pure():
    assert store.serving_run_id(date(2020, 9, 22)) == "serving_2020-09-22"
    assert store.eval_run_id(D, date(2020, 9, 22)) == "eval_2020-09-15_2020-09-22"


def test_blend_ties_are_broken_by_article_id_not_by_float_summation_error():
    """Regression: 0.1 + 0.2 != 0.3 in floating point. Article `late` (id A17) collects 0.1 (popularity) + 0.2
    (age band) and article A16 collects 0.3 (repurchase): mathematically tied, so the smaller article id (A16) must
    come first, whatever the summation order or thread count."""
    extra = [*buy("tie_c", 16, 5), *buy("tie_o1", 17, 1, 10), *buy("tie_o2", 17, 1, 10)]
    con = make_con(extra)
    con.executemany("INSERT INTO gold.dim_customer VALUES (?,?)", [("tie_c", "35-44"), ("tie_o1", "35-44"), ("tie_o2", "35-44")])
    cfg = cfg_for(weights={"repurchase": 0.3, "bought_together": 0.0, "age_band_popularity": 0.2, "popularity": 0.1},
                  popularity={"pool_size": 1}, age_band_popularity={"pool_size": 1})
    cfg["blend"]["rrf_k"] = 0
    assert 0.1 + 0.2 > 0.3  # the float trap this test is built on
    for threads in (1, 4):
        con.execute(f"SET threads = {threads}")
        r = recs(con, cfg, "blend", targets=["tie_c"])
        assert [x[1] for x in r["tie_c"]][:2] == [a(16), a(17)]
        assert r["tie_c"][0][2] == r["tie_c"][1][2]  # published scores are tied too
