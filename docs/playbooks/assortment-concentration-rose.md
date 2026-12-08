---
playbook: assortment-concentration-rose
question_tree: why_assortment_concentration_changed
skill: analysis-assortment-review
metrics: [top1pct_concentration, top1pct_sales, top1pct_articles, articles_sold, new_articles, avg_sales_per_article, sales]
---
# Playbook: assortment concentration rose

Use when a small set of articles seems to carry more of the sales. Question tree: `why_assortment_concentration_changed`. Skill: `analysis-assortment-review`.

## Trigger
- `top1pct_concentration` (share of `sales` made by the top 1% of articles, `BR12`) is higher than last period.
- Merchandising asks "are we relying on a few hits?" or "is the long tail dying?".

## First checks
1. `query_metrics(["top1pct_concentration","top1pct_sales","top1pct_articles","articles_sold","avg_sales_per_article","new_articles","sales"], "month", [p1, p2], domain="product")`.
2. Did total `sales` move? Concentration can rise because the tail sold less, with no change in the hits.
3. Did `articles_sold` (breadth of the range actually selling) shrink? The top 1% threshold is a count of articles, so a smaller `articles_sold` changes who is in the top.
4. `get_data_status("product")` and `explain_metric("top1pct_concentration", "product")`.
5. `analyze_rca("top1pct_concentration", "month", p1, p2, domain="product")`: it may report that the segment branches are skipped (see below).

## The question tree to follow
`why_assortment_concentration_changed`: no KPI decomposition; branches `index_group`, `garment_group`, `colour_group`. Stop at 80% or depth 3.
Because the ratio is rank-based, each segment has its own top 1%. Read each segment's `top1pct_concentration` with `get_breakdown(...)` or `query_metrics(..., breakdown="index_group", domain="product")` and compare segment values as rates.

## How to read the result
- `top1pct_concentration` = `top1pct_sales` / `sales`. It is non-additive: never sum or average the segment values.
- Compare a segment's own concentration in p1 and p2. Which segment moved most is a statement about rates, not about contributions to a total.
- "Explains 80%" is not available for this ratio when the tool skips the mix-versus-rate split. Say so, and do not invent a share.
- Quote changes in percentage points: 13.3% to 12.6% is -0.7 pp.
- A rise with stable `articles_sold` points at hits; a rise with falling `articles_sold` points at range narrowing.

## Typical causes in fashion retail (hypotheses, not facts)
- A seasonal hit or a viral item takes share from the tail.
- Range narrowing: fewer articles in sale (stock, supply or phase-out), which no stock data here can confirm.
- Fewer new articles (`new_articles`, launch-censored by `BR08`) means less variety late in the season.
- A basics-heavy period (plain tops, socks) concentrates sales on a few staples.

## What NOT to conclude
- No stock, margin, markdown or promotion data: supply effects cannot be separated from demand.
- Early articles are excluded from lifecycle metrics (`BR08`); `new_articles` is not "all launches".
- Channel is not a product dimension and `BR05` is not used here.
- Gross price index (`BR01`); no causal claim; the sample is a subset of the catalogue, so concentration depends on its size.

## Next actions
- Report the two values in percent, the change in pp, and the breadth (`articles_sold`) in both periods.
- List the segments whose own concentration moved most; ask the category team for the context.
- If the top group is a single `index_group`, run `analysis-why-sales-changed` for the same periods.
- Ask `semantic-steward` for a segment-level additive helper if the 80% rule is needed here.
