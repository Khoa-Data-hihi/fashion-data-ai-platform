---
name: build-portal-page
description: UI/UX workflow for pages of the fashion-data-ai-platform portal (FastAPI + vanilla HTML/CSS/JS) — page brief, layout from docs/design/ui-guidelines.md, design tokens, chart choice via the dataviz skill, API contract with app-engineer, empty/loading/error states, accessibility, and a Playwright screenshot review. Use it for any new tab or analysis page (Overview, Trends, Customers, Products, Recommendations, Question board, Review desk, Catalog, Platform, Alerts, Ask AI, analysis-catalog pages), and whenever a page looks cluttered, slow or confusing.
---

# Build a portal page

## 1. Brief (write it in the PR/task before coding)
- **Who** uses it and **which question** it answers in one sentence.
- **Numbers shown:** metric ids from the semantic layer (never new formulas in JS).
- **Interactions:** filters (period, dimension), drill-down target (often the Question board).

## 2. Layout
- Follow `docs/design/ui-guidelines.md`: grid, spacing, type scale, colour tokens. Create the guidelines in Phase 1/7 if missing:
  tokens, component list (KPI tile, chart card, table, filter bar, banner), chart rules.
- Top of every page: title, one-line purpose, "data as of 2020-09-22", period selector.
- KPI tiles first, then the main chart, then detail table. One primary message per page.

## 3. Charts
Load the `dataviz` skill before choosing a chart or colours. Label units ("price index", "%"), start bars at zero,
show the comparison period, no colour-only meaning, text alternative for each chart.

## 4. Data contract
Agree the endpoint with `app-engineer`: path, params, response keys (`data`, `period`, `data_through`, `status`).
The page never sums breakdown rows or recomputes ratios.

## 5. States
Loading skeleton · empty ("no data for this filter") · error (message + retry) · draft-metric badge · Ask AI hidden when not configured.

## 6. Verify
- Keyboard-only walk-through; contrast check.
- Playwright: open the page, wait for data, screenshot to `var/screenshots/<page>.png`, fail on console errors.
- **Look at the screenshot** and fix what a first-time user would misread. Then `ops-verify-and-log`.
