# Domain: reco (recommendations)

Status: **built and certified on the synthetic sample** (6 metrics, 3 marts); **not yet evaluated on the real H&M data.**
Owner: `semantic-steward` (definitions, change log), `data-engineer` (marts), `ml-engineer` (engine in `reco/`). Design: [design §10](../design.md#10-recommendations-the-providers-question). Engine details and results: [`reco/README.md`](../../reco/README.md).
The marts are documented in the reco section of [`warehouse/dbt/README.md`](../../warehouse/dbt/README.md) (generated, owned by the data engineer).
Numbers here are aggregates from the synthetic sample, so they prove the tooling, not H&M facts.

## 1. Sources
| Source | Table | Used for |
|---|---|---|
| transactions | `silver.transactions` (cutoff-bounded: only rows on or before the cutoff) | history, popularity, repurchase, co-occurrence, validation-week purchases |
| customers | `silver.customers` | age band (BR07), customer segments |
| articles | `silver.articles` | catalogue size for coverage; article attributes in tool answers |
| Python engine tables (schema `reco`, outside dbt) | `reco.reco_predictions`, `reco.reco_eval`, `reco.reco_runs` | stored predictions, evaluation rows, run parameters |
| dbt marts | `gold.mart_reco_*` (read the `reco` tables as sources) | the semantic layer and tools |

## 2. Definitions
- **AP@12** (one customer): sum of precision@r at every rank r where the prediction is a true purchase, divided by `min(12, distinct true articles)`; duplicates in the list are dropped first.
- **MAP@12** = mean AP@12 over customers who bought something in the validation week; a customer with purchases but no recommendations scores 0. Setup: train to 2020-09-15, validate 2020-09-16 to 2020-09-22.
- **recall@12** = distinct hits in the top 12 / distinct true articles (not capped at 12).
- **coverage** = distinct articles recommended / articles in the catalogue.
- **repurchase share** = recommended items the customer bought before the cutoff / recommended items.
- **lift vs popularity** (`lift_vs_popularity_map`) = a model's MAP@12 / the `popularity` baseline's MAP@12 in the same run and segment; below 1 means worse than global popularity.
- **customers_evaluated** = customers with a purchase in the validation week.
- Five models: `popularity`, `age_band_popularity`, `repurchase`, `bought_together`, `blend` (weighted reciprocal-rank fusion). Parameters are fixed a priori in `reco/config.yml`, never tuned on the validation week.
- All six metrics are **non-additive**: segment rows and model rows are never summed; ratios are stored per run, not recomputed.
- Period label: `YYYY-MM-DD..YYYY-MM-DD (cutoff YYYY-MM-DD)`; `period_type` is `validation_window`.

## 3. Rules used
BR07 (age bands for `age_band_popularity` and the age-band segment), BR02 (activity level: `lapsed`, `active_frequent`, `active_light` are built on the activity definition; thresholds in `reco/config.yml`), BR06 (dates). BR11 and BR12 (approved 2026-12-08) are not used here. The blend weights are hand-set parameters, not business rules.

## 4. Marts and semantic layer
Three marts, not four (an evaluation run has no daily grain; exception documented in `warehouse/dbt/README.md`): `mart_reco_period` (run catalogue), `mart_reco_metrics_period` (per run x model x breakdown; stored measures incl. `lift_vs_popularity_map`), `mart_reco_data_status`. An `on-run-start` guard creates empty typed `reco` tables on a fresh warehouse; its DDL is duplicated from `reco/store.py` and a drift test ties them.
Semantic file: `semantic/reco/metrics.yml` (6 metrics, all non-additive; `model` is an `always_present` dimension; breakdowns: age band, activity level, customer type); tree `where_reco_underperforms`.

## 5. Reconciliation (what is tested, how)
- **Unit tests:** 16 hand-computed MAP@12 / recall / coverage cases written before the code; engine tests on hand-made histories, a **no-leakage** test (a purchase after the cutoff changes nothing), cold start, chunk invariance, table schemas, idempotence, and a determinism test with an engineered 0.1+0.2 vs 0.3 tie.
- **Integration:** a copy of the sample warehouse; serving under 1/2/4/8 threads x 1/4/8 chunks x 3 repeats gives byte-identical prediction tables; evaluation MAP equal to 12 decimals.
- **Golden questions** (`evals/reco` 42, `evals/reco_tools` 39 = 81): **25 are INDEPENDENT** re-derivations from `silver` (five models x four breakdown grids, six measures; the QA agent re-implemented the co-occurrence and the reciprocal-rank blend in SQL and all 65 stored evaluation rows matched). The rest are **CONSISTENCY** checks against stored tables or the answer itself (mart vs `reco_eval`, A10, the serving list, which comes from the same engine on a later cutoff). Questions for `bought_together` and `blend` run on the sample only (90-day self-join).
- **Mutation proofs:** `map_at_12` read from `recall_at_12` fails 29 goldens; a profile whose `lines` is off by one fails 3.
- **Cross-check:** 50 customers re-computed with independent pandas code matched the engine exactly.
- **Certification scope:** synthetic sample only. Outstanding: `reco.evaluate` on the full data, then the goldens with `FDP_TARGET=full`.

## 6. Exports and MCP tools
- `query_metrics` (domain `reco`, one row per model; `model` is always in the row key), `explain_metric`, `get_question_tree("where_reco_underperforms")`.
- `recommend_for_customer(customer_id, k=12)`: the blend's list from the latest serving run with the reason of each item; refuses malformed or unknown ids and shows only the first 8 characters of an id.
- `get_customer_profile(customer_id)`: purchase aggregates only (no transaction rows).
- Alert **A10**: the blend's overall MAP@12 strictly below popularity's in the latest run (`warning`); segments with lift < 1 are informational evidence.
- **Refusals:** `query_daily`, `get_trend`, `get_breakdown` ("reco has no daily grain", use `query_metrics` with a `breakdown`); `compare_periods`, `analyze_rca` (periods are evaluation runs, not comparable time periods). Under a data scope A5/A8/A9 are refused; A10 continues.

## 7. Change log
| Date | Change | Why / effect |
|---|---|---|
| 2026-12-07 | Engine built: five baselines, evaluation and serving runs, tables in schema `reco` | Phase 5 started (N49, N51) |
| 2026-12-07 | First evaluation on the synthetic sample: blend 0.0247 MAP@12 vs popularity 0.0231, age-band popularity 0.0284 | Validates the pipeline only; blend not tuned; weak synthetic repurchase signal (N50) |
| 2026-12-07 | Three marts (no daily), `ensure_reco_sources` guard, 6 draft metrics, tree `where_reco_underperforms` | N52, N58 |
| 2026-12-07 | `always_present: true` on the `model` dimension | A row without a model key would mix five models (N59) |
| 2026-12-07 | Tools `recommend_for_customer`, `get_customer_profile`; alert A10 (not fired on the sample) | N59, N60 |
| 2026-12-07 | 6 metrics `certified` by 81 golden questions (25 independent), synthetic sample only | QA gate (N65, N66) |
| 2026-12-07 | Ranking made deterministic: `DECIMAL` terms, scores rounded to 9 decimals before ranking | Review major: float sums in parallel swapped ranks 11/12; evaluation unchanged, 39 serving positions (19 customers) changed (N62, N68) |
| 2026-12-07 | Period label now carries the cutoff | Two runs with the same window would mix (N63) |
| 2026-12-07 | DDL-drift test between `reco_guard.sql` and `reco/store.py` | Duplicated DDL had no test (N63, N67) |
| 2026-12-07 | Open: real-data evaluation; blend weights untuned | docs/design.md §18 |
| 2026-12-07 | Phase 6: playbook `recommendations-underperform` and skill `analysis-reco-diagnostics` use this domain (draft report on the synthetic sample); `similar_articles` is text similarity, not a recommender, and is not part of this domain's metrics | N78 |
