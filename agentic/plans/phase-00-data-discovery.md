# Phase 0 — Data & discovery

**Goal:** get the H&M data onto disk reproducibly, understand its quirks, and freeze the problem statement and KPI list.
**README sections:** §1, §2, §6, §7.6
**Entry criteria:** Kaggle account; competition rules accepted; `~/.kaggle/kaggle.json` present; ~10 GB free disk.
**Agents:** lead `data-engineer`; also `semantic-steward`, `business-analyst`, `qa-eval-engineer`, `docs-writer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `data-engineer` | Minimal `pyproject.toml` (`uv init`; deps: kaggle, duckdb, pyarrow) — Phase 1 completes it | `ops-verify-and-log` | `uv sync` works |
| 2 | `data-engineer` | `scripts/fetch_data.py`: download only the 3 CSVs → `warehouse/data/landing/hm/`, SHA-256 → `warehouse/data/snapshot.json`, convert to `warehouse/data/raw/hm/*.parquet` (`article_id` as text), `--verify` mode | `optimize-performance` | `--verify` → 3/3 hashes match; Parquet row counts = CSV row counts |
| 3 | `data-engineer` | Profile and write `docs/data-discovery.md`: row counts, date range, nulls (age), duplicate rows, price distribution, weekly sales by `sales_channel_id` Feb–Jun 2020, disk sizes | — | Doc has every item; **aggregates only** |
| 4 | `semantic-steward` | Confirm BR05 (channel mapping) from step 3; re-check BR03/BR08 cut-offs against the real date range; draft `semantic/business_rules.yml` with BR01–BR10 (`approved`) | `build-business-rule` | YAML parses; BR05 value backed by the step-3 evidence |
| 5 | `business-analyst` | `docs/problem-statement.md`: KPI tree, question bank (≥ 15 questions by type), data limits | `build-question-tree` | Each question maps to a planned metric or is marked out of scope |
| 6 | `data-engineer` | `scripts/make_sample.py`: synthetic H&M-shaped data (~5k customers, ~2k articles, ~200k rows, store-closure pattern) → `warehouse/data/sample/` | — | Same columns/types as full Parquet; deterministic seed |
| 7 | `docs-writer` | docs/design.md §2 storage table sizes, §18 open questions (close BR05, hardware) | — | `check_docs.py` passes |

## Checks (qa-eval-engineer, `ops-verify-and-log`)
- `uv run python scripts/fetch_data.py --verify`
- schema equality sample vs full (script or pytest)
- privacy grep: no 64-character hex ids or raw rows in `docs/`, `logs/`, `warehouse/data/sample/` is synthetic
- `python agentic/tools/check_docs.py`

## Airflow
`ingest` stage is already in the default `FDP_STAGES`; trigger once with `target=full` in WSL2 if Airflow is set up (optional).

## Done when
Snapshot frozen and verified · data quirks documented · BR05 confirmed · problem statement written · sample committed · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-00-data-discovery.md.
Follow AGENTS.md hard rules (no raw H&M rows anywhere). Delegate each step to its owner subagent,
run the gates, write the build-log entry and the retro, then summarise results and open questions for me.
```
