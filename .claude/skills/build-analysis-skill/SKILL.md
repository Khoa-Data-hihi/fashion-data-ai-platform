---
name: build-analysis-skill
description: Packages a repeatable business analysis of fashion-data-ai-platform as an analysis-* skill (.claude/skills/analysis-<name>/SKILL.md) that people, Claude Code, the portal and the MCP server (as a prompt) can all run the same way — steps, tools, question tree, checks, report template and a golden run. Use it in Phase 6 for the six planned analysis skills (why-sales-changed, weekly-business-review, customer-cohort-review, assortment-review, reco-diagnostics, data-health), and whenever an analysis has been done by hand twice.
---

# Build an analysis skill

## Skeleton to create
```markdown
---
name: analysis-<name>
description: <what business question it answers, with which data, and when to use it — be specific and a little pushy>
---
# <Title>
## Inputs        periods (ISO weeks/months), optional filters
## Steps         1..n, each naming the MCP tool and arguments; follow semantic/question_trees/<id>.yml if one applies
## Checks        totals reconcile with the '(All)' row · data_through cited · only certified metrics · data limits stated
## Report        write docs/reports/<date>-<name>-<slug>.md using the template below, status: draft
## Template      front matter (docs/design.md §13.4) + Summary (3–5 bullets) · Evidence table · Drivers · Caveats · Next questions
```

## Steps
1. Do the analysis once by hand with the MCP tools; note every tool call — that becomes the Steps list.
2. Write the skill; keep it under ~150 lines; explain *why* each check exists.
3. Register it as an MCP prompt (ask `app-engineer`, `build-mcp-tool`).
4. Golden run with `qa-eval-engineer` (`build-eval-case`, skill section).
5. Add it to docs/design.md §13.3 and to the portal "analysis drawer" (ask `ui-ux-builder`).

## Rules learned in Phase 6
- **Reports follow the evidence contract** (docs/design.md §13.4, `docs/reports/README.md`): every number in the report is covered by an `evidence` entry (tool, args, path, value) cited in the same sentence, row or list item. Run `uv run python -m fdp_mcp.reports check docs/reports/<file>.md` before reporting; a report that does not pass is not done.
- **No spelled-out numbers** ("thirty-seven percent" is refused); write digits with an evidence id. Do not rely on exemptions: only exact labels (ISO weeks, dates, ids, real age bands, `top 5`, `MAP@12`) are exempt.
- **Tolerance is absolute**, at most 1% of the value; `scale` is 1, 100, 0.01 or 1000. Never widen a tolerance to make a check pass; fix the evidence.
- **Hypotheses are labelled** ("Hypothesis to check: ..."). Never state facts about H&M that a tool did not produce, in the skill, the playbook or the report; playbooks feed `search_knowledge` and so Ask AI.
- **A golden run is recorded** in `evals/skills/<skill>/golden_run.yml` (fixed inputs, 5 key numbers) by `qa-eval-engineer`; say in the report that the sample data is synthetic.
