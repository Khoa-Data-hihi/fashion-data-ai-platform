---
name: audit-alignment
description: Cross-project consistency audit for fashion-data-ai-platform — runs the automated setup/docs/semantic checks and then cross-reads design decisions, AGENTS.md, agent and skill files, phase plans, dbt marts, data definitions, metrics, business rules, question trees, MCP tools, golden questions, portal pages and the build log, reporting every place where two sources disagree, with owner and severity. Use it at the end of every phase, after parallel agent work, before a release, or whenever outputs of different agents might conflict.
---

# Audit alignment

## 1. Automated checks (run all, record results)
```bash
python agentic/tools/check_agent_setup.py   # agents ↔ skills ↔ plans ↔ design roster ↔ AGENTS.md
python agentic/tools/check_docs.py          # Markdown links, anchors, code fences
uv run python -m fdp_mcp.server --check     # from Phase 3: YAML ↔ definitions ↔ DB ↔ rules ↔ trees
uv run python scripts/check_definitions.py  # from Phase 2: definition coverage
```

## 2. Cross-reads (only those in scope for the phase)
| Pair | Question |
|---|---|
| `docs/decisions.md` newest decisions ↔ code/docs | Is anything still built the superseded way? |
| docs/design.md §6/§7 ↔ `semantic/` ↔ marts | Same metric names, formulas, additivity? |
| `business_rules.yml` ↔ dbt vars ↔ metric descriptions ↔ tests | Same values everywhere; each approved rule has a test? |
| docs/design.md §8 ↔ `fdp_mcp` tools ↔ golden questions ↔ analysis skills | Every tool documented, tested and used as described? |
| Portal pages ↔ API ↔ metric status | Pages only show certified metrics or label drafts? |
| `logs/build-log.md` ↔ `logs/runs/` | Every "pass" backed by a run output? |
| Agent files ↔ actual edits (git diff) | Did agents stay in their owned paths? |

## 3. Report → `logs/alignment/<YYYY-MM-DD>-<scope>.md`
```
# Alignment — <scope> — <date>
Verdict: aligned | minor issues | misaligned
## Automated checks   (command → result)
## Mismatches
| # | Severity | Source A (path: quote) | Source B (path: quote) | Correct per | Owner |
## Notes
```
Severity: **blocker** (wrong numbers or broken rule) · **major** (contract/doc mismatch users will hit) · **minor** (wording, stale link).
"Aligned" only when nothing above minor remains. Add a build-log line pointing to the report.
