---
playbook: recommendations-underperform
question_tree: where_reco_underperforms
skill: analysis-reco-diagnostics
metrics: [map_at_12, recall_at_12, coverage, repurchase_share, lift_vs_popularity_map, customers_evaluated]
---
# Playbook: recommendations underperform

Use when a recommendation model scores low, or alert `A10` flags the blend below popularity. Question tree: `where_reco_underperforms`. Skill: `analysis-reco-diagnostics`.

## Trigger
- `map_at_12` of the blend is at or below the `popularity` baseline (`lift_vs_popularity_map` of 1 or lower).
- `A10` (recommendation quality) lists segments below popularity.

## First checks
1. `query_metrics(["map_at_12","recall_at_12","coverage","repurchase_share","lift_vs_popularity_map","customers_evaluated"], "validation_window", domain="reco")`: one row per model; the keys carry the model.
2. `get_data_status("reco")`: which run, how many evaluated customers.
3. `list_alerts()`: look for `A10` and its `evidence` list of weak segments.
4. `explain_metric("map_at_12", "reco")`: Kaggle definition, cutoff 2020-09-15, window 2020-09-16..2020-09-22.
5. Breakdowns, one at a time: `query_metrics([...], "validation_window", breakdown="age_band" | "activity_level" | "customer_type", domain="reco")`.

## The question tree to follow
`where_reco_underperforms` is a single-run segmentation, not a period comparison: the reco domain has no calendar periods. Branches: `age_band`, `activity_level`, `customer_type`. Stop when a segment has `lift_vs_popularity_map` below 1 and holds at least 20% of the evaluated customers, or depth 2.

## How to read the result
- `lift_vs_popularity_map` = the model's `map_at_12` / the popularity baseline's, inside the same segment. Below 1 is worse than recommending bestsellers.
- Check segment size with `customers_evaluated`: a tiny segment (a few customers) has a noisy lift, even when extreme.
- Segments of one dimension add up to the `(All)` row's `customers_evaluated` for that model; scores never add up or average across rows.
- `coverage` (share of the catalogue shown) and `repurchase_share` (slots that are items already bought) explain behaviour: a high repurchase share with low `recall_at_12` hints at stale lists.
- Compare models with each other, never to a total across models.

## Typical causes (hypotheses, not facts)
- Repurchase-heavy blends fail with lapsed customers, whose old items no longer fit.
- Popularity beats personalisation where history is thin (new customers) or the segment is homogeneous.
- A short validation window (seven days) adds noise; one week of data is a weak judge of a seasonal change.

## What NOT to conclude
- On the synthetic sample the numbers validate tooling only; they say nothing about H&M.
- No clicks, impressions or randomised A/B tests: MAP@12 is an offline proxy, not business uplift, and no causal claim holds.
- Do not read a high `coverage` as quality; it only says the model shows many different articles.
- `BR05` is not used here, but segment definitions (`activity_level`) follow `BR02` and `BR09`.

## Next actions
- Report the weakest segments with size, lift and a one-line hypothesis.
- Propose a fix experiment (for example a lapsed-customer fallback to popularity) and label it "to test offline first".
- Re-run after the next model run; cite `run_id` and `data_through`.
- For one customer, `recommend_for_customer` and `get_customer_profile` show the list and profile (aggregates only; never paste raw rows).
