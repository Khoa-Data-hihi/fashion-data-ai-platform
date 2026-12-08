---
playbook: online-share-jumped
question_tree: why_online_share_changed
skill: analysis-weekly-business-review
metrics: [online_share, online_sales, store_sales, sales]
---
# Playbook: online share jumped

Use when the share of sales made online moves sharply week over week. Question tree: `why_online_share_changed`.

## Trigger
- Alert `A9` (online share moved by 5 percentage points or more week over week) fired; it already carries RCA causes.
- A dashboard tile for `online_share` looks very different from last week.

## First checks
1. `list_alerts(as_of)`: find the `A9` row and its `evidence.change_pp`, `prev_period`, `period`.
2. `query_metrics(["online_share","online_sales","store_sales","sales"], "week", [p1, p2])`: did online rise, store fall, or both?
3. `get_data_status("sales")`: is the second week complete? A partial week distorts a ratio.
4. `explain_metric("online_share")`: formula is `online_sales` / `sales`, with `BR05` caveat.
5. `analyze_rca("online_share", "week", p1, p2)`: mix versus rate per segment.

## The question tree to follow
`why_online_share_changed`: `online_share` = `online_sales` / `sales`, `sales` = `store_sales` + `online_sales`.
1. Decompose first: did `online_sales` rise or did `store_sales` fall? (the numerator and the denominator).
2. Then `index_group`, `age_band`, `club_member_status`.
3. Stop when one branch explains at least 80% of the change, or depth 3.

## How to read the result
- A ratio cannot be summed over segments. The tool splits each segment's effect into **rate** (the segment's own online share moved) and **mix** (the segment's weight in total sales moved). The two add up exactly to the change of the ratio.
- Mostly rate: the same kind of customer buys more online now. Mostly mix: the sales base shifted towards segments that already buy online.
- "Explains 80%" is the segment's share of the total change in percentage points; one segment can exceed 100% when others offset it.
- Quote changes in percentage points (pp), not percent of percent: 28.8% to 35.0% is +6.1 pp.

## Typical causes in fashion retail (hypotheses, not facts)
- Hypothesis: a fall of store sales alone (for example fewer opening days, if the business confirms it) pushes the share up with no change in online demand; check `sales` by `sales_channel` with `compare_periods`.
- An online-only event or launch lifts online sales in a few segments.
- A small base: a segment with few sales swings its own rate strongly; check its `weight`.
- Seasonal assortment that sells more online (for example, items with a size or colour range).

## What NOT to conclude
- `BR05`: channel codes 1 = Store and 2 = Online are assumed, unconfirmed. If wrong, this whole playbook inverts: always carry the caveat.
- No web or session data: "more visitors online" versus "better conversion" cannot be separated.
- Do not add or average `online_share` across segments or periods.
- Gross price index only (`BR01`); no causal claim; no region view.

## Next actions
- Check whether `sales` itself moved (`sales-dropped.md`): a share can rise only because store sales fell.
- Cite the `A9` alert id and period in the weekly review.
- If the top driver is one age band or club status, name it as "where it moved", and propose a follow-up for CRM.
- Ask the data owner to confirm `BR05`. Hypothesis: if the real data shows a large drop of one channel exactly when the other rises, that supports the 1 = Store mapping; check with the BR05 SQL in `docs/data-discovery.md`.
