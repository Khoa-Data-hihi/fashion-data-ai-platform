---
name: build-mcp-tool
description: How to add or change a tool or prompt in the fdp_mcp MCP server of fashion-data-ai-platform — pure SQL builder plus bound parameters, read-only DuckDB, semantic-layer validation, scope, output shaping (MAX_ROWS, data_through), a precise tool description for LLMs, unit tests without a database, and docs/design.md §8 update. Use it for any new MCP tool (breakdown, trend, compare, RCA, describe_*, business rules, search, recommendations) or analysis prompt, and when an existing tool returns wrong, slow or confusing output.
---

# Build an MCP tool

## Shape of every tool
```
tool(args) → validate args against semantic spec → build_<x>_query(spec, args) -> (sql, params)   [pure]
          → run on read-only DuckDB (timeout, row cap) → shape rows → {data, period, data_through, notes}
```
Pattern: pure SQL builders + YAML-validated identifiers + bound DuckDB `?` parameters
(`mcp_server/src/fdp_mcp/sql_builders.py`, `registry.py`: `validate_spec`, `validate_db`).

## Steps
1. **Contract first:** name, arguments (types, defaults, allowed values from the YAML), output keys. Write the tool
   description for an LLM reader: what it answers, when *not* to use it, the rules (never sum breakdown rows, cite `data_through`).
2. **Pure builder** in `sql_builders.py` / `rca.py`; identifiers only from the loaded spec; values only as parameters.
3. **Unit tests** in `tests/unit/` with the fake spec fixture: SQL shape, parameter list, rejection of unknown metric/dimension,
   refusal to sum non-additive metrics. RCA: hand-computed fixture where contributions are known.
4. **Wire** the tool in `server.py`; register any analysis prompt from `.claude/skills/analysis-*/SKILL.md`.
5. **Check:** `uv run python -m fdp_mcp.server --check`, unit tests, then one integration call on the sample warehouse.
6. **Docs:** update the docs/design.md §8 table (status column: implemented / planned) and `mcp_server/README.md`; tell `qa-eval-engineer` to add golden questions.

## Output rules
- Always include `period`, `data_through`, metric `status` (draft metrics are labelled).
- Cap rows at `MAX_ROWS` (300) and say when truncated.
- Errors are explicit and actionable ("unknown dimension 'region'; available: …") — agents recover from those.

## Rules learned in Phases 3-4
- **Errors:** raise `FdpError`, which subclasses the MCP `ToolError`; with mcp 2.3 any other exception hides its message from the client. Decorate tool functions with `@_guard`.
- **Certification:** `require_certified` is a Python argument only (golden-question runner, tests); never expose it as an MCP parameter. Default `FDP_REQUIRE_CERTIFIED=true`.
- **BR05 caveat:** results that touch `sales_channel`, `online_sales`, `store_sales`, `online_share` or `store_share` add the "assumed, not confirmed" note automatically while a rule has `confirmed: false`
  (`tools.UNCONFIRMED_TRIGGERS`); add new trigger columns there. `online_share` split by channel is 0% or 100% by construction: add a note.
- **One dimension per period-mart call:** refuse two dimensions on a non-additive metric and name the alternative (`query_daily`, additive only). Select rows with `breakdown`.
- **Domain-aware trees:** `analyze_rca` uses an explicit `tree`, else a tree whose `root_metric` matches and whose branch dimensions all exist in the metric's domain, else the domain's own daily-mart dimensions. Never use a dimension the domain lacks.
- **Alerts:** a metric id in several domains is reported once (`sales` wins); per-domain extras go in `ALERT_KEY_METRICS` (certified period-mart metrics only). A8 does not fire on a level shift; say so.
- **Tests:** call the tool functions directly (unit: fake spec + small synthetic warehouse; integration: sample warehouse copy), plus **one** stdio smoke test that starts the server, lists the tools and calls `get_data_status`.
  RCA maths get exactness proofs (shares sum to 1; mix + rate = change of the ratio; LMDI contributions sum to the total change).

## Rules learned in Phase 6
- **Search tools return `index_status`** (`ok | stale | missing`, with the rebuild command, plus the embedding backend) and say so in `notes` when the index is BM25-only; never fake a ranking.
- **Prompts live in `prompts.py`**: one MCP prompt per `analysis-*` skill (name = skill name with `-` to `_`). Two skills that map to one name raise `PromptNameCollision`; a malformed `SKILL.md` is skipped with a warning and must never stop the server. Collapse input values to one line so they cannot forge prompt structure.
- **docs/design.md §8 lists exactly the registered tools** with status `implemented`; a test compares it with `--list-tools` and with the golden coverage, so update the table in the same task.
- **One agent edits `server.py` and `tools.py` per round**; others work in new files and the orchestrator wires them in.
