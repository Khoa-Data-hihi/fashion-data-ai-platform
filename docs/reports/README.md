# docs/reports/

Analyses produced by the analysis workflows (docs/design.md 13.4). Reports hold aggregates only and are committed to Git, so every version is tracked.
File name: `<date>-<skill>-<slug>.md`. Backend: `mcp_server/src/fdp_mcp/reports.py`.

## Status flow
```mermaid
flowchart LR
    A[draft<br/>workflow output] --> B[reviewed<br/>a person checked it] --> C[published<br/>pre-check passes]
```
A workflow writes `status: draft` and `reviewer: null` only. A person moves a report forward (CLI below, later the portal's
Review desk). Only draft -> reviewed -> published is allowed. The reviewer must be a person: tool or model names are refused, and so is the report's own `generated_by` value.

## Contract
```yaml
---
title: Why did sales change between 2020-W10 and 2020-W14?
question: ...
skill: analysis-why-sales-changed
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-why-sales-changed)
status: draft               # draft | reviewed | published
reviewer: null              # a person's name once reviewed (reviewed_at is added by the CLI)
evidence:
  - {id: E1, tool: analyze_rca, args: {metric: sales, period_type: week, p1: 2020-W10, p2: 2020-W14},
     path: "total_change.pct", value: -0.372, display: "37.2%", scale: 100, tolerance: 1.0e-6}
---
```
`path` uses the golden-question syntax (`a.b`, `a[0]`, `a[key=value]`, `a[*].b`). `display`, `scale` and `tolerance`
are optional. The body cites every number as `37.2% [E1]` (the id right after the number or at the end of the same
sentence). Exempt: ISO weeks and months, dates, ids (BR05, Q12, E1, W10), years, list and step numbers, age bands,
numbers in code spans, fences, headings and comments. The body must say the sample data is **synthetic**, and channel
evidence needs the BR05 (assumed mapping) caveat.

## Commands
```bash
uv run python -m fdp_mcp.reports check docs/reports/<file>.md       # or --all; re-runs every evidence tool call; exit 1 on failure
uv run python -m fdp_mcp.reports list
uv run python -m fdp_mcp.reports review docs/reports/<file>.md --reviewer "Your Name" [--publish]
```
Pre-checks: front matter and status values, reviewer present for reviewed/published, every `[E#]` defined and every
evidence id used, every number traced, each evidence re-executed and equal to `value` within tolerance, displayed
numbers equal `round(value * scale, d)`, `data_through` equal to the tools', the synthetic and BR05 caveats.
Publishing requires the pre-check to pass.
