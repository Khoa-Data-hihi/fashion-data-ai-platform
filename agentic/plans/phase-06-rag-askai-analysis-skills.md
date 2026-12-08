# Phase 6 — RAG + Ask AI + analysis skills + review desk

**Goal:** search over business context and products, the optional Ask AI module, six packaged analysis skills, and the review desk.
**README sections:** §11, §13.3, §13.4
**Entry criteria:** Phase 5 ✅.
**Agents:** lead `business-analyst`; also `app-engineer`, `qa-eval-engineer`, `docs-writer`, `code-reviewer`.

## Steps
| # | Owner | Task | Skills | Acceptance check |
|---|---|---|---|---|
| 1 | `business-analyst` *(parallel with 2)* | `docs/playbooks/*.md` (≥ 5, e.g. "online share jumped") | — | Each playbook links to metrics and a question tree |
| 2 | `app-engineer` *(parallel with 1)* | `rag/build_index.py` (business + product indexes), `retriever.py`; tools `search_knowledge`, `search_articles`, `similar_articles` | `build-mcp-tool`, `optimize-performance` | Retrieval tests: known query → expected doc in top 3 |
| 3 | `business-analyst` | Six skills: `analysis-why-sales-changed`, `analysis-weekly-business-review`, `analysis-customer-cohort-review`, `analysis-assortment-review`, `analysis-reco-diagnostics`, `analysis-data-health` | `build-analysis-skill` | Each run by hand once; report drafted |
| 4 | `app-engineer` | Register the skills as MCP prompts; `apps/portal/ask_ai.py` (Claude API, hidden without key, no streaming, limits, log) | `build-mcp-tool` | Load the `claude-api` skill first; without a key → "not configured" |
| 5 | `qa-eval-engineer` | Golden runs per skill (`evals/skills/`); Ask AI QA set (`evals/ask_ai/`, ~40 cases) + runner | `build-eval-case` | Golden runs pass; Ask AI ≥ 85% when a key is available |
| 6 | `app-engineer` | Review desk backend: `docs/reports/` front matter, status flow, pre-checks (numbers trace to tool calls) | `build-mcp-tool` | Pre-check rejects a report with an untraced number |

## Checks
Retrieval tests · skill golden runs · Ask AI eval (only with key; otherwise logged as skipped) · code review · alignment audit (docs/design.md §11/§13 ↔ skills ↔ prompts ↔ evals).

## Airflow
Enable `search`: `FDP_STAGES=ingest,transform,semantic,ml,search,quality`.

## Done when
All skills have passing golden runs · review desk pre-checks work · build-log ✅ (Ask AI eval ✅ or ⚠️ skipped-no-key).

## Kickoff prompt
```text
Use the run-phase skill to execute agentic/plans/phase-06-rag-askai-analysis-skills.md. Ask AI is optional: if ANTHROPIC_API_KEY is missing, build it but log its eval as skipped.
```
