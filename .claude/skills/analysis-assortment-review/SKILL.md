---
name: analysis-assortment-review
description: "Reviews the product range for a month: concentration of sales in the top 1% of articles (BR12), breadth of articles sold, new articles, sales per article, and which index group is more or less concentrated (question tree why_assortment_concentration_changed). Use it when merchandising asks 'are we relying on a few hits?', 'is the range narrowing?' or 'is the long tail shrinking?'."
---
# Assortment review

Playbook: `docs/playbooks/assortment-concentration-rose.md`. Question tree: `why_assortment_concentration_changed`. Domain: `product`. Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- period_type: `month` (default) or `week`
- p1: base period label, for example `2020-07`
- p2: comparison period label, for example `2020-08`
- dimension: optional product dimension to profile, one of `index_group`, `garment_group`, `colour_group`
- slug: optional short name for the report file

## Steps
1. `get_data_status(domain="product")`: note `data_through`.
2. `list_periods(domain="product", period_type=<period_type>)`: both labels exist and are complete.
3. `get_question_tree(id="why_assortment_concentration_changed")`.
4. `query_metrics(metrics=["sales","articles_sold","new_articles","top1pct_concentration","avg_sales_per_article"], period_type, periods=[p1, p2], domain="product")`: the range tiles.
5. `analyze_rca(metric="top1pct_concentration", period_type, p1, p2, domain="product")`: read `total_change.change_points`; the segment branches may be skipped for this rank-based ratio, in which case say so.
6. `get_breakdown(metric="top1pct_concentration", period_type, period=p1, dims=[<dimension>], domain="product")` and again with `period=p2`: compare each segment's own concentration as a rate; the `total` must equal the tile.
7. Optional: `get_trend(metric="articles_sold", grain="month", start, end, domain="product")` for the breadth over time.
8. Long-tail curves and lifecycle (`lifecycle`) are not exposed by a tool: state the gap.

## Checks
- Totals reconcile: the breakdown `total` equals the `(All)` tile; segment concentrations are never summed or averaged. WHY: the ratio is rank-based and non-additive.
- `data_through` cited; periods complete. WHY: freshness.
- New articles read with BR08 in mind (launch-censored). WHY: early articles are excluded, so it is not all launches.
- Moves quoted in percentage points; level versus direction: the sample subset makes the level depend on its size. WHY: avoid over-reading a synthetic level.
- No "explains X%" for concentration unless the tool returns it. WHY: a mix-vs-rate split would be wrong here.
- No supply, stock, margin or promotion claims. WHY: no such data exist.
- BR01 stated (gross price index). Every number has an evidence id. WHY: pre-check.

## Report
Write `docs/reports/<date>-assortment-review-<slug>.md` (for example `docs/reports/2026-12-07-assortment-review-2020-08.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-assortment-review
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-assortment-review)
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
Inputs: `period_type=month`, `p1=2020-07`, `p2=2020-08`, `dimension=index_group`. Report: `docs/reports/2026-12-07-assortment-review-2020-08.md`.
| Number | Tool | Path | Expected |
|---|---|---|---|
| Concentration 2020-08 | `query_metrics` | `data[period=2020-08].metrics.top1pct_concentration` | 0.12565629 |
| Move in points | `analyze_rca` | `total_change.change_points` | -0.7 |
| Articles sold 2020-08 | `query_metrics` | `data[period=2020-08].metrics.articles_sold` | 1534 |
| New articles 2020-08 | `query_metrics` | `data[period=2020-08].metrics.new_articles` | 9 |
| Ladieswear concentration 2020-08 | `get_breakdown` | `data[values.index_group=Ladieswear].value` | 0.16050641 |
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
