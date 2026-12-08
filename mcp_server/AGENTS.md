# AGENTS.md — mcp_server/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `app-engineer`. Design: docs/design.md §8, §7.3.
Package: `mcp_server/src/fdp_mcp/` (`fdp_mcp`).

## Rules
- **Clients never send SQL.** Build SQL from YAML-validated identifiers plus bound parameters only.
- Serving is **read-only**: open `fdp.duckdb` with `read_only=True`. Only `dbt build` and `reco/` write.
- No domain-specific code: tools read the semantic YAML and the four-mart contract (docs/design.md §7.4). Exception: a domain may omit `tables.daily` (reco); daily, trend, breakdown, compare and RCA tools then refuse it (`Spec.has_daily`).
- Customer-level tools (`customers.py`) take one customer id, validate it, bind it as a parameter and return that customer's data only; never print a full id in logs or tests (first 8 characters).
- Never expose `non_additive` metrics to summing tools. Never sum breakdown rows.
- Answers default to `certified` metrics; label `draft`. Say "price index", never a currency.
- Tool results are aggregates; cap rows (at most 300). No raw-row dumps in outputs, logs or tests.
- Start-up `--check` runs `validate_spec` and `validate_db`; keep it passing.
- Errors are `FdpError` (subclass of the MCP `ToolError`). `require_certified` is a Python argument only, never an MCP parameter. Results touching unconfirmed rules (BR05) carry the caveat automatically.
- Each new tool gets a unit test (no data) and an entry in docs/design.md §8.

## Commands
```bash
uv run ruff check . && uv run pytest tests/unit -q
uv run python -m fdp_mcp.server --check
uv run pytest tests/integration -q                     # needs a built warehouse
```
Skill: `build-mcp-tool`.
