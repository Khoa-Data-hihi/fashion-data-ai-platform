---
playbook: sales-dropped
question_tree: why_sales_changed
skill: analysis-why-sales-changed
metrics: [sales, active_customers, visits_per_customer, items_per_visit, avg_item_price]
---
# Playbook: sales dropped

Use when someone says "sales are down" for a week or month. Question tree: `why_sales_changed`. Skill: `analysis-why-sales-changed`.

## Trigger
- An alert `A5` (weekly drop of 30% or more) fired on `sales`, `units`, `visits` or `active_customers`.
- A weekly or monthly `sales` number looks lower than the previous period.

## Before you explain anything
- Is the later period complete and the data fresh? A partial period (BR06) always looks like a drop.
- Was the move already flagged by an alert (`A5`, `A8`)?
- Does the number look plausible? If not, start with [data looks wrong](data-looks-wrong.md).

## How to think about it
Sales = active customers x visits per customer x items per visit x item price. First find **which factor** moved,
then **where** it moved. The order of the drill-down and the stop rule are defined once, in the question tree
[`why_sales_changed`](../../semantic/question_trees/why_sales_changed.yml). The exact tool calls are the steps of the
skill [`analysis-why-sales-changed`](../../.claude/skills/analysis-why-sales-changed/SKILL.md).

## How to read the result
- "Explains 80%" means one segment's change equals 80% or more of the net change of the total. Contributions of one dimension add up to 100%.
- A value above 100% is possible when other segments moved the other way (they offset). Say "explains 115% of the net change, the other channel offset it", never "115% of sales".
- KPI split (LMDI, exact): each factor gets a signed share of the change. A fall in `active_customers` means fewer buyers; a fall in `visits_per_customer` means the same buyers came less often.
- `sales` is additive: segment changes may be summed inside one dimension, never across two dimensions.
- Rate versus mix applies to ratios (see `online-share-jumped.md`), not to `sales`.

## Typical causes in fashion retail (hypotheses to test, not facts)
- Hypothesis: a loss of store traffic (the cause is not in the data) shows as a store-channel fall with online flat or up.
- Season change: a category (knitwear, outdoor) peaks and fades; look at `garment_group`.
- Calendar effects: a holiday or a promotion in the base week inflates p1 (no promotion data exists here).
- Price or discount mix: a fall in `avg_item_price` with stable units hints at mix to cheaper items (gross price index only).
- Fewer buyers (`active_customers`) versus smaller baskets (`items_per_visit`): different owners (acquisition versus merchandising).

## What NOT to conclude
- No net sales: `BR01` says gross price index only; never say revenue, euros or margin.
- The channel split depends on `BR05` (store = 1, online = 2), assumed and unconfirmed: state the caveat every time.
- No web, session or campaign data: "traffic dropped" cannot be separated from "conversion dropped".
- Descriptive attribution, not causal: the tool says where, not why. No regional view (hashed postal code).
- Never sum rows of a breakdown to get a total; use the total of the tool result (the `(All)` row).

## Next actions
- Report the answer as: change in total, top branch with its share, KPI factor, caveats, `data_through`.
- If the change sits in one channel, check `analyze_rca("online_share", ...)` for the same weeks (`online-share-jumped.md`).
- If it sits in one product group, run `analysis-assortment-review`.
- If the number looks implausible, switch to `data-looks-wrong.md` before explaining it.
- Save the result as a draft report with `analysis-why-sales-changed`; a person reviews it.
