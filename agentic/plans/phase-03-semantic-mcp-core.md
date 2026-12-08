# Phase 3 — Semantic layer + MCP core

**Goal:** the `sales` semantic layer (metrics, glossary, business rules) served by `fdp_mcp` with the 7 core tools plus `describe_*` and `get_business_rules`.
**README sections:** §7.2, §7.3, §7.6, §8, §19
**Entry criteria:** Phase 2 ✅.
**Agents:** lead `app-engineer`; also `semantic-steward`, `qa-eval-engineer`, `code-reviewer`, `docs-writer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `semantic-steward` | `semantic/sales/metrics.yml` (formula, depends_on, additivity, status), `semantic/glossary.yml`, final `semantic/business_rules.yml` | `build-metric`, `build-business-rule` | YAML parses; every `depends_on` column has a definition |
| 2 | `app-engineer` | `fdp_mcp`: spec loader, `validate_spec`, `validate_db`, rule↔dbt-var check, pure SQL builders, 7 core tools, `describe_table`, `describe_column`, `get_business_rules`, `--check` | `build-mcp-tool` | `--check` exit 0 on sample |
| 3 | `qa-eval-engineer` | Unit tests for builders and validation; golden questions for every sales metric | `build-eval-case` | Unit + integration pass; metrics set to `certified` after their golden question passes |
| 4 | main session | Add `.mcp.json` registering `fdp_mcp` (server name `fdp`) for coding agents and Claude Desktop instructions in README | — | Claude Code lists `mcp__fdp__*` tools |
| 5 | `docs-writer` | docs/design.md §8 table matches the tools; `docs/domains/sales.md` with change log | — | `check_docs.py` |

## Checks
Unit tests · `--check` · `pytest tests/integration -q` (sample; full locally) · manual: ask Claude Code "sales by index group last month" → answered via `query_metrics`, cites `data_through` · code review · alignment audit (scope: docs/design.md §7–§8 ↔ semantic ↔ tools ↔ golden questions).

## Airflow
Enable the `semantic` stage: `FDP_STAGES=ingest,transform,semantic`.

## Done when
`--check` passes · golden questions pass · MCP works from Claude Code · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-03-semantic-mcp-core.md. Use pure SQL builders, YAML-validated identifiers and bound parameters; never copy raw data.
```
