---
name: analysis-why-sales-changed
description: "Answers 'why did sales change between two weeks or months?' with a checkable root-cause memo: KPI split (active customers, visits, items per visit, item price), then channel, index group, garment group and age band, following the question tree why_sales_changed. Use it whenever someone says sales dropped, jumped or looks off between two periods, or after alert A5 fires; do not explain a sales move without it."
---
# Why did sales change?

How to read the result and what not to conclude: playbook [sales dropped](../../../docs/playbooks/sales-dropped.md). Question tree: `why_sales_changed` (read it with `get_question_tree`). Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- metric: root metric, default `sales` (any certified additive metric of the domain works the same way)
- period_type: `week` or `month`
- p1: base period label, for example `2020-W10` or `2020-03`
- p2: comparison period label, for example `2020-W14`
- domain: optional, default `sales`
- slug: optional short name for the report file

## Steps
1. `get_data_status(domain="sales")`: note `data_through`. WHY: a partial or stale period fakes a drop.
2. `list_periods(domain="sales", period_type=<period_type>)`: confirm p1 and p2 exist and `is_partial` is false; if p2 is partial say so and stop or switch to the last complete period.
3. `get_question_tree(id="why_sales_changed")`: read the decomposition, branch order and stop rule.
4. `analyze_rca(metric, period_type, p1, p2, domain)`: read `total_change`, then `kpi_split.drivers` (exact shares), then `branches` in tree order (`sales_channel`, `index_group`, `garment_group`, `age_band`) and `stopped_because`.
5. `compare_periods(metric, period_type, p1, p2, dim="sales_channel", domain)`: same total with absolute and percent change per channel.
6. `get_breakdown(metric, period_type, period=p2, dims=["sales_channel"], domain)`: its `total` must equal `total_change.p2`.
7. If one branch explains the stop-rule share (a value above 100% means others offset it), stop; else continue to the next branch up to depth 3. Optional context: `list_alerts(as_of=<end of p2>)` for rule `A5`.
8. Write the report (below). Say what the data cannot answer.

## Checks
- Totals reconcile: `compare_periods` total, `analyze_rca` `total_change` and the `get_breakdown` total agree; never sum breakdown rows into a total. WHY: breakdown rows can hide `(All)` mismatches.
- `data_through` is in the front matter and the text. WHY: readers must know how fresh the numbers are.
- Both periods are complete (`is_partial` false). WHY: a running period always looks lower.
- Only certified metrics (the tool refuses otherwise). WHY: draft metrics have no golden tests.
- BR05 caveat carried whenever a channel is named; BR01 stated (gross price index, no net sales). WHY: both are assumptions or limits the reader cannot see.
- No causal wording: say "explains", "where it moved", not "caused". WHY: the data is observational and has no web or campaign data.
- Every number has an evidence id. WHY: the pre-check rejects untraced numbers.

## Report
Write `docs/reports/<date>-why-sales-changed-<slug>.md` (for example `docs/reports/2026-12-07-why-sales-changed-w10-vs-w14.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-why-sales-changed
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-why-sales-changed)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: <fdp_mcp tool name>
    args: {<the exact arguments>}
    path: "<a.b[key=value].c>"
    value: <number as returned>
    display: "<as shown in the text>"   # or scale: 100
    tolerance: <optional, absolute, at most max(1e-6, 1% of |value|)>
---
# <title>
## Summary          3-5 bullets, each number followed by [E<n>]; last bullet: the synthetic-sample caveat when it applies
## Evidence index   table: id range, what, tool (no numbers)
## Drivers          numbered, hypotheses labelled "hypothesis, not a finding"
## Caveats          BR05 assumed, BR01 gross price index, no web data, descriptive not causal, data_through
## Next questions   2-4 follow-ups, each naming a tool or playbook
```

## Golden run
Inputs: `metric=sales`, `period_type=week`, `p1=2020-W10`, `p2=2020-W14`, `domain=sales`.
Expected numbers, tool calls and paths are kept in one place only:
[golden_run.yml](../../../evals/skills/analysis-why-sales-changed/golden_run.yml)
(report: `docs/reports/2026-12-07-why-sales-changed-w10-vs-w14.md`).
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
