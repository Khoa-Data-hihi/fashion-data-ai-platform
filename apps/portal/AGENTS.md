# AGENTS.md — apps/portal/

Local rules on top of the root [AGENTS.md](../../AGENTS.md). Owners: `app-engineer` (`*.py`),
`ui-ux-builder` (`static/`, design). Design: docs/design.md §12, §11.

## Rules
- FastAPI + vanilla JS. No Docker, no cloud storage, no build step that needs a server.
- Read-only warehouse access, through the MCP/registry layer; never accept SQL from the browser.
- **Ask AI is optional**: hidden and disabled without `ANTHROPIC_API_KEY`; the portal works fully without it.
  Only aggregates (at most 300 rows) may reach the Claude API.
- Show shortened `customer_id`s. Label money-like numbers "price index". Never render or log raw rows.
- Follow `docs/design/ui-guidelines.md` (tokens, components, chart rules) once it exists.
- Never show a `non_additive` metric as a summed total; `'(All)'` rows come from the mart.
- Review-desk reports are written under `docs/reports/` with the front matter from docs/design.md §13.4.

## Commands
```bash
uv run ruff check . && uv run pytest tests/unit -q
uv run uvicorn apps.portal.main:app --reload           # Phase 7 (planned)
uv run pytest tests/ui -q                              # Playwright, planned
```
Skill: `build-portal-page`.
