# reco: recommendations (the competition question)

## Purpose

The H&M competition asks one question: **which 12 articles will each customer buy in the next 7 days?**
This package answers it with five explainable baselines, scores them with MAP@12 on a time-based hold-out
and writes top-12 lists, each with a reason. Design: docs/design.md section 10; local rules: [AGENTS.md](AGENTS.md).
Baselines only: a LightGBM ranker is still on the backlog.

## Metrics (`metrics.py`, tested by hand-computed cases)

- **AP@12** for one customer: add up precision@r at every rank r where the prediction is a true purchase, and divide by
  `min(12, number of distinct true articles)`. Each true article counts once; duplicate predictions are dropped first.
- **MAP@12** = mean AP@12 over customers who bought something in the validation week (customers with no purchase have
  no AP and are left out; a customer with purchases but no recommendations scores 0).
- **recall@12** = distinct hits in the top 12 / distinct true articles (not capped at 12).
- **coverage** = distinct articles recommended / articles in the catalogue (how much of the range is ever shown).
- **repurchase share** = recommended items the customer had bought before the cutoff / recommended items.

Worked example: top 4 predictions `x, a, y, b`, true articles `{a, b}`. Hits at rank 2 (precision 1/2) and rank 4
(precision 2/4). AP@12 = (0.5 + 0.5) / min(12, 2) = **0.5**.

## The five baselines

1. **popularity**: the 12 most sold articles (units) in the last 7 days before the cutoff, same list for everyone.
2. **age_band_popularity**: the same, counted inside the customer's age band; empty or small bands are filled by global popularity.
3. **repurchase**: the customer's own earlier articles, ranked by recency-weighted frequency (a purchase loses half its weight every 60 days).
4. **bought_together**: articles often bought by the same customers within 14 days of each other (item-item similarity),
   used to extend the customer's recent articles. Articles already owned are not suggested.
5. **blend**: weighted reciprocal-rank fusion of 1-4 (`weight / (rrf_k + rank)`, summed). The `reason` of each
   recommendation is the baseline that contributed most. A customer with no history (cold start) gets the age-band list
   (`age_band_popularity`; global `popularity` when the age band is unknown).

All parameters, with their meaning, are in [config.yml](config.yml). Values are fixed a priori, not tuned on the validation week.
Everything uses transactions on or before the cutoff only (a unit test proves a later purchase changes nothing).

## Timeline

```mermaid
flowchart LR
    A["2018-09-20<br/>data start"] --> B["train: data up to 2020-09-15<br/>(evaluation run)"]
    B --> C["validation week<br/>2020-09-16 .. 2020-09-22"]
    C --> D["serving run: train up to as_of 2020-09-22<br/>predict the next 7 days"]
```

## Tables written (schema `reco`, outside dbt's schemas, so `dbt build` never drops them)

| Table | Columns |
|---|---|
| `reco.reco_predictions` | `customer_id, rank, article_id, score, reason, model, as_of_date` (top 12 of the blend for every customer who ever purchased; `score` is comparable only inside one customer) |
| `reco.reco_eval` | `run_id, model, segment_type, segment, customers, map_at_12, recall_at_12, coverage, repurchase_share, evaluated_at, cutoff_date, validation_start, validation_end` (segment types: `overall` = `(All)`, `age_band`, `activity_level`, `customer_type`; never sum segment rows) |
| `reco.reco_runs` | `run_id, kind, as_of_date, cutoff_date, params_json, created_at, code_version` |

Runs are idempotent: `eval_<cutoff>_<validation_end>` and `serving_<as_of>` replace their own rows. Activity level
(config `activity`): `new` (no earlier purchase), `lapsed` (last purchase > 90 days before the cutoff),
`active_frequent` (>= 4 purchase days in the last 365), `active_light`. `customer_type` is `new` or `existing`.

## How to run

From the repository root (DuckDB has one writer: stop the portal or MCP server first). The database comes from
`FDP_TARGET` / `FDP_DUCKDB_PATH` (see `fdp_mcp.env`); `--target sample|full` overrides `FDP_TARGET`.

```bash
uv run python -m reco.evaluate     # train <= 2020-09-15, score 2020-09-16..22, write reco.reco_eval
uv run python -m reco.baselines    # train <= 2020-09-22, write reco.reco_predictions
uv run pytest tests/unit/test_reco_metrics.py tests/unit/test_reco_engine.py -q
uv run pytest tests/integration -q -m integration -k reco   # on a copy of the sample warehouse
```

Only aggregates are printed. Speed (set-based SQL, no per-customer Python loops): sample 0.6 s (evaluation) and 0.8 s (serving);
a synthetic set of 7.8M lines / 197k customers took 21 s and 28 s. The full data (31.8M lines, 1.37M customers) is
expected in the order of 5-15 minutes for serving (customers are processed in hash chunks to bound memory; the
co-occurrence self-join over the last 90 days is the heaviest step). Not measured on the real data yet.

## Results on the sample (SYNTHETIC data, not H&M: numbers show the pipeline works, not real quality)

Evaluation run `eval_2020-09-15_2020-09-22`, 840 customers with a purchase in the validation week.

| Model | MAP@12 | recall@12 | coverage | repurchase share |
|---|---|---|---|---|
| popularity | 0.0231 | 0.0702 | 0.0060 | 0.2419 |
| age_band_popularity | 0.0284 | 0.0724 | 0.0205 | 0.2453 |
| repurchase | 0.0180 | 0.0497 | 0.7685 | 1.0000 |
| bought_together | 0.0123 | 0.0336 | 0.5050 | 0.0935 |
| **blend** | 0.0247 | 0.0660 | 0.7525 | 0.8929 |

The blend beats global popularity on MAP@12 by a small margin but not age-band popularity; the synthetic sample has weak
repurchase signal, so the repurchase-heavy blend gains little. Do not read quality into these numbers. Segment
rows are in `reco.reco_eval`.

## Determinism rule

Rankings never depend on parallel float summation order (thread count, chunk count, repeated runs). Score contributions are
cast to fixed-point `DECIMAL(24,15)` per term, summed exactly, rounded to 9 decimals **before** ranking, and ties are
broken by `article_id` ascending (the blend's `reason` ties by contribution, then baseline priority). Co-occurrence
similarities are rounded to 9 decimals before their neighbour ranking. Tests: a unit test with an engineered
0.1+0.2 vs 0.3 tie, and an integration test that serves under 1/2/4/8 threads x 1/4/8 chunks x 3 repeats (byte-identical
prediction tables) and checks evaluation MAP to 12 decimals. The fix did not move the evaluation table below
(identical to 12 decimals); it changed 39 list positions (19 customers) in the serving table. Period labels in the
dbt mart carry the cutoff: `2020-09-16..2020-09-22 (cutoff 2020-09-15)`.

## Limits

- Baselines only; no ML ranker, no content features (colour, product type), no price or channel signals.
- The sample is synthetic, so the ranking of models here says nothing about the real data.
- Blend weights are hand-set, not learned. `bought_together` only suggests new articles, so it is weak on its own.
- Standalone `repurchase` and `bought_together` return fewer than 12 items for customers with little history.
- Full-data timings are estimates.

## How it plugs into the platform

- **dbt reco marts** (Phase 5 step 3) read `reco.reco_eval` / `reco.reco_predictions` as sources and publish `gold.mart_reco_*`.
- **Semantic layer**: metrics MAP@12, recall@12, coverage and repurchase share come from `reco_eval`.
- **MCP tools**: `recommend_for_customer` reads `reco.reco_predictions` (read-only); `get_customer_profile` can show the reasons.
- **Alert A10**: fires when the blend's overall `map_at_12` falls below the popularity baseline's in the latest `reco.reco_eval` run.

Modules: `config.yml` + `config.py` (parameters), `data.py` (cutoff-bounded tables), `candidates.py` (set-based SQL
per baseline), `baselines.py` (engine, blend, serving CLI), `evaluate.py` (evaluation CLI), `metrics.py`, `store.py` (tables).
