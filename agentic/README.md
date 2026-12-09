# agentic/ — how AI agents build this project

This folder shows **how the AI agents are set up and driven** to execute the fashion-data-ai-platform plan.
The real agent files stay where the tools expect them; this page maps them. Design background: docs/design.md §13–§15.

```
            AGENTS.md / CLAUDE.md  (rules every agent reads)
                         │
   you ──► main session = orchestrator ──(skill: run-phase)──► agentic/plans/phase-NN-*.md
                         │ delegates each step
     ┌──────────┬────────┼─────────┬──────────────┬──────────────┐
 data-engineer  app-engineer  semantic-steward  business-analyst  ui-ux-builder
     └──────────┴────────┬─────────┴──────────────┴──────────────┘
                         │ gates, in order
      qa-eval-engineer → code-reviewer → alignment-auditor → docs-writer
                         │
     logs/build-log.md · logs/alignment/ · agentic/retros/   (hooks warn along the way)
```

## Where things live
| What | Path |
|---|---|
| Rules for every agent | [`AGENTS.md`](../AGENTS.md), [`CLAUDE.md`](../CLAUDE.md) |
| Subagents (9) | [`.claude/agents/`](../.claude/agents/) |
| Skills (22: 16 build/ops + 6 analysis) | [`.claude/skills/`](../.claude/skills/) |
| Hooks (warn only) | [`.claude/settings.json`](../.claude/settings.json), [`.claude/hooks/`](../.claude/hooks/) |
| Phase plans + kickoff prompts | [`plans/`](plans/) |
| Phase retros (local only) | `agentic/retros/` |
| Setup checks | [`tools/check_agent_setup.py`](tools/check_agent_setup.py), [`tools/check_docs.py`](tools/check_docs.py) |
| Build & test log (local only) | `logs/build-log.md` |

## The agents
| Agent | Job | Main skills |
|---|---|---|
| `data-engineer` | Build & optimise the data pipeline: download, sample, dbt silver/gold/marts, data definitions, Airflow DAG | `build-dbt-model`, `build-data-definitions`, `build-add-domain`, `build-airflow-dag`, `optimize-performance` |
| `app-engineer` | Build & optimise Python apps: MCP server and tools, recommendations, RAG, portal API, optional Ask AI | `build-mcp-tool`, `optimize-performance`, `review-code` |
| `semantic-steward` | Semantic layer, glossary, business rules, question-tree structure; reviews definitions | `build-metric`, `build-business-rule`, `build-question-tree`, `build-data-definitions`, `build-add-domain` |
| `business-analyst` | Frame business problems, KPI and question trees, playbooks, analysis skills, draft reports | the six `analysis-*` skills, `build-question-tree`, `build-analysis-skill` |
| `ui-ux-builder` | Portal UI/UX: guidelines, pages, charts, accessibility, screenshots | `build-portal-page`, `dataviz`, `optimize-performance` |
| `qa-eval-engineer` | Tests, golden questions, rule tests, evals; runs verification; writes the build log | `build-eval-case`, `ops-verify-and-log`, `review-code` |
| `code-reviewer` | Read-only review: correctness, SQL safety, privacy, performance | `review-code`, `optimize-performance` |
| `alignment-auditor` | Checks that all agents' outputs agree with each other and with the decisions | `audit-alignment` |
| `docs-writer` | README, docs, ADRs, retros | `ops-verify-and-log` |

The main session itself uses `run-phase` (orchestration) and closes every task with `ops-verify-and-log`.
`code-reviewer`, `alignment-auditor`, `docs-writer` and `ui-ux-builder` run on `model: sonnet` to save tokens; the
other agents inherit the main session's model because their mistakes are costly (data, definitions, tests, tools).
Every agent loads a skill with the Skill tool, or reads `.claude/skills/<name>/SKILL.md` when that tool is unavailable.

## How to run a phase
1. Open the plan, e.g. [`plans/phase-00-data-discovery.md`](plans/phase-00-data-discovery.md), and check its entry criteria.
2. Paste its **Kickoff prompt** into Claude Code (the main session in this repo).
3. The main session follows `run-phase`: one todo per step, delegates each step to its owner subagent, checks each acceptance criterion.
4. Gates: `qa-eval-engineer` verifies → `code-reviewer` reviews → `alignment-auditor` audits → `docs-writer` updates docs and writes the retro.
5. Read the build-log entry and the alignment report; answer the open questions the session lists.

## Phases
| Phase | Plan | Lead agent |
|---|---|---|
| 0 | [Data & discovery](plans/phase-00-data-discovery.md) | `data-engineer` |
| 1 | [Scaffold + agent setup](plans/phase-01-scaffold.md) | `app-engineer` |
| 2 | [dbt medallion: sales](plans/phase-02-dbt-sales.md) | `data-engineer` |
| 3 | [Semantic + MCP core](plans/phase-03-semantic-mcp-core.md) | `app-engineer` |
| 4 | [customer + product + analytics](plans/phase-04-customer-product-analytics.md) | `app-engineer` |
| 5 | [Recommendations](plans/phase-05-recommendations.md) | `app-engineer` |
| 6 | [RAG + Ask AI + analysis skills](plans/phase-06-rag-askai-analysis-skills.md) | `business-analyst` |
| 7 | [Portal](plans/phase-07-portal.md) | `ui-ux-builder` |
| 8 | [CI + polish](plans/phase-08-ci-polish.md) | `qa-eval-engineer` |
| 9 | [Stretch](plans/phase-09-stretch.md) | depends on item |

## Improving the setup
After each phase (or phase group, then `phases-NN-MM.md`), `docs-writer` writes `retros/phase-NN.md`: what the agents got wrong and what was changed in a skill,
an agent file or `AGENTS.md` because of it. Skills can be evaluated and tuned with the skill-creator workflow once the
code they describe exists (from Phase 3).

Check the setup any time: `python agentic/tools/check_agent_setup.py`.
