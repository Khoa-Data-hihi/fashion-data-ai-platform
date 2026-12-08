# Phase 7 — Portal

**Goal:** the FastAPI + vanilla JS portal with all tabs, readable and verified by screenshots.
**README sections:** §12 (incl. §12.1 analysis catalog notes), §13.4
**Entry criteria:** Phase 6 ✅.
**Agents:** lead `ui-ux-builder`; also `app-engineer`, `qa-eval-engineer`, `business-analyst`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `ui-ux-builder` | Finalise `docs/design/ui-guidelines.md`; page briefs for every tab | `build-portal-page` | Briefs reviewed by business-analyst |
| 2 | `app-engineer` | Portal API routers (kpis, trends, customers, products, reco, question board, review desk, catalog, platform, alerts, ask) reusing MCP tool functions | `build-mcp-tool` | API tests |
| 3 | `ui-ux-builder` | Pages: Overview, Trends, Customers, Products, Recommendations, Platform, Semantic catalog, Question board, Review desk, Alerts, Ask AI (only if configured) | `build-portal-page` | Screenshot per page reviewed |
| 4 | `ui-ux-builder` | Merge the §12.1 catalog items that fit existing tabs (Pareto/ABC, RFM, cohort, drill-down, what-if); list the rest for the backlog "Analysis lab" | `build-portal-page` | §12.1 "Merge with" column honoured |
| 5 | `qa-eval-engineer` | `tests/ui/` Playwright: every tab loads, no console errors, screenshots saved | `build-eval-case` | `pytest tests/ui -q` |

## Checks
API tests · Playwright · keyboard/contrast pass · code review · alignment audit (portal ↔ API ↔ metric status ↔ docs/design.md §12).

## Airflow
No new stage.

## Done when
Local demo runs end to end on sample and full · screenshots reviewed · build-log ✅.

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-07-portal.md. Load the dataviz skill before any chart work.
```
