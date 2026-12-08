# AGENTS.md — tests/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `qa-eval-engineer`. Design: docs/design.md §14.6.

## Rules
- Layers: `unit/` (no data, no network), `integration/` (marker `integration`, needs a built sample or full
  warehouse), `ui/` (marker `ui`, Playwright), `warehouse/orchestration/` (needs Airflow, skipped otherwise).
- Unit tests must run on a fresh clone after `uv sync`; use fixtures (fake semantic spec) and the synthetic sample.
- **No raw H&M rows** in fixtures, snapshots, expected outputs or failure messages. Synthetic data only.
- Tests must not need `ANTHROPIC_API_KEY` or the network (mock the Claude API).
- Test behaviour and contracts (mart columns, total-row rules, additivity, ISO weeks, `article_id` text), not
  implementation details. A bug fix comes with a test that fails without it.
- Do not weaken or delete a test to make it pass; log the failure instead.
- Failing or skipped checks are written in `logs/build-log.md`, never hidden.

## Commands
```bash
uv run ruff check . && uv run pytest tests/unit -q
uv run pytest tests/integration -q -m integration     # needs a built warehouse (sample); one writer: no dbt build meanwhile
uv run pytest tests/ui -q                              # Playwright, planned
```
Skill: `ops-verify-and-log`.
