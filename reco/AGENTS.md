# AGENTS.md — reco/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `app-engineer`. Design: docs/design.md §10.

## Rules
- Goal: the provider's question, top-12 per customer, measured by **MAP@12** on a time-based hold-out.
  Compare every model with the baselines (popularity, repurchase) before claiming a gain.
- Outputs go to tables in **schema `reco`** (`reco_predictions`, `reco_eval`, `reco_runs`), outside dbt's schemas so `dbt build` never drops them; dbt reads them as sources and publishes `gold.mart_reco_*`. `reco/` is, with `dbt build`, the only writer of the warehouse.
- No leakage: features and candidates use only data before the hold-out start; `as_of_date` = 2020-09-22.
- `article_id` is text. Never deduplicate transactions; repeat purchases are signal.
- Every recommendation carries a reason (repurchase, trending in segment, bought together).
- Do not print or commit raw rows or customer-level lists; report aggregates (MAP@12, coverage).
- Seeded and deterministic runs; evaluation code has unit tests on the synthetic sample.

## Commands
```bash
uv run ruff check . && uv run pytest tests/unit -q
uv run python -m reco.evaluate --target sample         # writes reco.reco_eval (stop the MCP server/portal first: one writer)
uv run python -m reco.baselines --target sample        # writes reco.reco_predictions
```
Skills: `build-mcp-tool` (for `recommend_for_customer`), `review-code`.
