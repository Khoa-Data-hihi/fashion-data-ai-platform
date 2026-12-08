---
name: optimize-performance
description: Measure-first performance work for fashion-data-ai-platform — slow dbt builds or high memory on the 31M-row DuckDB warehouse, slow MCP tool calls, slow RAG indexing or reco scoring, heavy portal pages. Use it whenever something is slow, runs out of memory, times out, or before scaling a step from the sample to the full data.
---

# Optimise performance

**Measure → change one thing → measure again → record both numbers.** Unmeasured "optimisations" are not accepted.

## Measure
- dbt: `uv run dbt build ... -s <model>` and read `warehouse/dbt/target/run_results.json` timings; `EXPLAIN ANALYZE` the compiled SQL in DuckDB.
- DuckDB: set `PRAGMA enable_profiling` for one query; watch `memory_limit` / `threads` (configure in `profiles.yml`).
- Python: `python -X importtime`, `cProfile` on the tool function, wall time on sample and full.
- Portal: response size and time per endpoint; Playwright trace for page load.

## Usual wins here
| Symptom | Try |
|---|---|
| Silver/gold slow on 31M rows | read Parquet directly (no CSV in hot paths); select only needed columns; pre-aggregate to `fact_visit` once and reuse |
| Out of memory | lower `threads`; `SET preserve_insertion_order=false`; break a giant join into staged tables |
| Distinct counts slow | compute once per period×dimension in `metrics_period`, not on the fly |
| MCP tool slow | query the mart, never silver; add the needed grain to the mart instead of aggregating per call |
| Reco scoring slow | candidate generation in SQL, rank only top-N per customer; score active customers only |
| RAG index slow | embed in batches, cache embeddings by article hash, rebuild only changed docs |
| Page heavy | server-side aggregation; send ≤ 300 rows; lazy-load secondary charts |

## Record
Before/after numbers, data target (sample/full), machine notes → build-log entry via `ops-verify-and-log`.
Correctness first: rerun the affected golden questions after any optimisation.
