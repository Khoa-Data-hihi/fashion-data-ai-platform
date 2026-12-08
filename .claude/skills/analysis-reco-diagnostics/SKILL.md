---
name: analysis-reco-diagnostics
description: "Diagnoses the recommendation models: MAP@12 and lift versus the popularity baseline for every model, then the weakest segments by age band, activity level and customer type (question tree where_reco_underperforms), with customer counts. Use it after every model run, when alert A10 fires, or when someone asks 'are the recommendations any good?' or 'where does the model fail?'."
---
# Recommendation diagnostics

Playbook: `docs/playbooks/recommendations-underperform.md`. Question tree: `where_reco_underperforms` (single-run segmentation, no period comparison). Domain: `reco`. Numbers come only from `fdp_mcp` tools and certified metrics; the platform sells gross price index, never currency.

## Inputs
- run: evaluation run, default the latest (period type `validation_window`)
- models: optional list of models to compare, default all (`blend`, `popularity`, `age_band_popularity`, `repurchase`, `bought_together`)
- breakdowns: optional, default `age_band`, `activity_level`, `customer_type`
- slug: optional short name for the report file

## Steps
1. `get_data_status(domain="reco")`: run counts and `data_through`.
2. `get_question_tree(id="where_reco_underperforms")`.
3. `query_metrics(metrics=["map_at_12","recall_at_12","coverage","repurchase_share","lift_vs_popularity_map","customers_evaluated"], period_type="validation_window", domain="reco")`: one row per model (the model is in `keys`); never total across models.
4. For each breakdown: `query_metrics(metrics=["map_at_12","lift_vs_popularity_map","customers_evaluated"], period_type="validation_window", breakdown=<breakdown>, domain="reco")`; compare the blend with popularity inside the same segment.
5. Apply the stop rule: lift below 1 and a large share of the evaluated customers (the segment count over the `(All)` count of the same model); otherwise list the segment as "to watch".
6. `list_alerts()`: read the `A10` evidence for weak segments; the numbers must agree with step 4.
7. Optional, one customer only: `recommend_for_customer(customer_id, k=12)` and `get_customer_profile(customer_id)`; never print raw rows.
8. Write the memo: models ranked by lift, weak segments with size, one hypothesis each.

## Checks
- Totals reconcile: segment `customers_evaluated` of one dimension add up to the `(All)` row of the same model; scores never sum or average across rows, segments or models. WHY: non-additive metrics.
- `data_through` and the evaluation window (cutoff 2020-09-15) cited. WHY: scores are valid only for that window.
- Segment size beside every lift. WHY: tiny segments give extreme, noisy lifts.
- Only certified metrics. WHY: they have golden questions.
- Synthetic-sample caveat in the text. WHY: the numbers validate tooling, not H&M behaviour.
- No uplift or causal claim: no clicks, impressions or randomised test exist. WHY: MAP@12 is an offline proxy.
- Every number has an evidence id. WHY: pre-check.

## Report
Write `docs/reports/<date>-reco-diagnostics-<slug>.md` (for example `docs/reports/2026-12-07-reco-diagnostics-validation-window.md`), `status: draft`, `reviewer: null`. Only a person sets `reviewed`.
Use the front matter of the template, one `evidence` entry per number in the body, and cite each number as `... fell 37.2% [E1]`
(the id right after the number or at the end of the sentence). WHY: the review desk pre-check traces every number to a tool call.
Write dates, period labels, ISO weeks and ids (BR05, Q12) as labels; they need no evidence. Put `display` or `scale: 100`
and `display`/`scale` on entries whose body text is rounded or shown as a percent. Leave `tolerance` out (exact) or keep it within max(1e-6, 1% of |value|); the checker refuses a larger one. Write every number in digits, never spelled out ('2 weeks', not 'two weeks'); write `1 = Store, 2 = Online` for channel codes.

## Template
```markdown
---
title: <text>
question: <text>
skill: analysis-reco-diagnostics
created: <YYYY-MM-DD>
data_through: <from the tools>
generated_by: analysis workflow (analysis-reco-diagnostics)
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
Inputs: latest run (`validation_window`), all models, default breakdowns. Report: `docs/reports/2026-12-07-reco-diagnostics-validation-window.md`.
| Number | Tool | Path | Expected |
|---|---|---|---|
| Blend MAP@12 | `query_metrics` | `data[keys.model=blend].metrics.map_at_12` | 0.0247 |
| Blend lift | `query_metrics` | `data[keys.model=blend].metrics.lift_vs_popularity_map` | 1.0678 |
| Evaluated customers | `query_metrics` | `data[keys.model=blend].metrics.customers_evaluated` | 840 |
| Lapsed lift (blend) | `query_metrics` (breakdown `activity_level`) | `data[keys.model=blend,value=lapsed].metrics.lift_vs_popularity_map` | 0.3102 |
| Age band 55+ lift (blend) | `query_metrics` (breakdown `age_band`) | `data[keys.model=blend,value=55+].metrics.lift_vs_popularity_map` | 0.4999 |
All reports from the sample warehouse carry: "synthetic sample: validates tooling, not H&M facts".
