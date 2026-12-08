---
title: "Recommendation diagnostics: blend versus popularity on the validation window"
question: "Where does the blend recommender underperform the popularity baseline on MAP@12, and is any weak segment large enough to matter?"
skill: analysis-reco-diagnostics
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-reco-diagnostics)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=blend].metrics.map_at_12"
    value: 0.0247
    display: "0.0247"
  - id: E2
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=popularity].metrics.map_at_12"
    value: 0.0231
    display: "0.0231"
  - id: E3
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=blend].metrics.lift_vs_popularity_map"
    value: 1.0678
    display: "1.07"
    tolerance: 0.0005
  - id: E4
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=blend].metrics.customers_evaluated"
    value: 840
  - id: E5
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=repurchase].metrics.lift_vs_popularity_map"
    value: 0.779
    display: "0.78"
    tolerance: 0.0005
  - id: E6
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=bought_together].metrics.lift_vs_popularity_map"
    value: 0.5347
    display: "0.53"
    tolerance: 0.0005
  - id: E7
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=age_band_popularity].metrics.lift_vs_popularity_map"
    value: 1.2297
    display: "1.23"
    tolerance: 0.0005
  - id: E8
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=blend].metrics.coverage"
    value: 0.7525
    display: "75.2%"
    scale: 100
    tolerance: 0.0005
  - id: E9
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=popularity].metrics.coverage"
    value: 0.006
    display: "0.6%"
    scale: 100
  - id: E10
    tool: query_metrics
    args: {"metrics": ["map_at_12", "recall_at_12", "coverage", "repurchase_share", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "domain": "reco"}
    path: "data[keys.model=blend].metrics.repurchase_share"
    value: 0.8929
    display: "89.3%"
    scale: 100
    tolerance: 0.0005
  - id: E11
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "age_band", "domain": "reco"}
    path: "data[keys.model=blend,value=55+].metrics.lift_vs_popularity_map"
    value: 0.4999
    display: "0.50"
    tolerance: 0.0005
  - id: E12
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "age_band", "domain": "reco"}
    path: "data[keys.model=blend,value=55+].metrics.customers_evaluated"
    value: 166
  - id: E13
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "activity_level", "domain": "reco"}
    path: "data[keys.model=blend,value=lapsed].metrics.lift_vs_popularity_map"
    value: 0.3102
    display: "0.31"
    tolerance: 0.0005
  - id: E14
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "activity_level", "domain": "reco"}
    path: "data[keys.model=blend,value=lapsed].metrics.customers_evaluated"
    value: 56
  - id: E15
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "activity_level", "domain": "reco"}
    path: "data[keys.model=blend,value=active_light].metrics.lift_vs_popularity_map"
    value: 0.9263
    display: "0.93"
    tolerance: 0.0005
  - id: E16
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "activity_level", "domain": "reco"}
    path: "data[keys.model=blend,value=active_light].metrics.customers_evaluated"
    value: 52
  - id: E17
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "customer_type", "domain": "reco"}
    path: "data[keys.model=blend,value=new].metrics.lift_vs_popularity_map"
    value: 6.9565
    display: "6.96"
    tolerance: 0.0005
  - id: E18
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "customer_type", "domain": "reco"}
    path: "data[keys.model=blend,value=new].metrics.customers_evaluated"
    value: 9
  - id: E19
    tool: query_metrics
    args: {"metrics": ["map_at_12", "lift_vs_popularity_map", "customers_evaluated"], "period_type": "validation_window", "breakdown": "customer_type", "domain": "reco"}
    path: "data[keys.model=blend,value=existing].metrics.lift_vs_popularity_map"
    value: 1.0386
    display: "1.04"
    tolerance: 0.0005
---

# Recommendation diagnostics: blend versus popularity on the validation window

## Summary
- Evaluation window 2020-09-16..2020-09-22 (cutoff 2020-09-15), run `eval_2020-09-15_2020-09-22`, 840 [E4] customers evaluated per model. MAP@12 of the blend is 0.0247 [E1] against 0.0231 [E2] for popularity: a lift of 1.07 [E3]. The blend is only slightly ahead.
- Other models, lift versus popularity: age-band popularity 1.23 [E7], repurchase 0.78 [E5], bought-together 0.53 [E6]. The repurchase and bought-together models are below the baseline.
- Behaviour: the blend recommends 75.2% [E8] of the catalogue against 0.6% [E9] for popularity, and 89.3% [E10] of its slots are articles the customer already bought.
- Question tree `where_reco_underperforms` (single-run segmentation): the segments of the blend below popularity are age band `55+` (lift 0.50 [E11], 166 [E12] customers), the lapsed segment (lift 0.31 [E13], 56 [E14] customers) and the active-light segment (lift 0.93 [E15], 52 [E16] customers). The new segment is far above (lift 6.96 [E17], 9 [E18] customers) and existing customers sit near the baseline (lift 1.04 [E19]).
- Stop rule: a segment needs a lift under the popularity baseline and a large share of the 840 [E4] evaluated customers. Age band `55+` is closest (166 [E12] of 840 [E4]) but is just under the size threshold; lapsed and active-light segments are small. No segment fully meets the stop rule, so the weak segments are reported as "to watch".
- Caveat: synthetic sample: validates tooling, not H&M facts.

## Evidence index
| id | what | tool |
|---|---|---|
| E1 to E3 | MAP@12 and lift of the blend | `query_metrics` |
| E4 | evaluated customers | `query_metrics` |
| E5 to E10 | other models and behaviour | `query_metrics` |
| E11 to E19 | weak and strong segments | `query_metrics` by `age_band`, `activity_level`, `customer_type` |

## Drivers
1. Lapsed customers: the blend leans on repurchase, which fails when the last purchases are old (hypothesis).
2. Age band `55+`: lowest lift of the age bands; popularity is strongest there (hypothesis: a homogeneous taste makes bestsellers hard to beat).
3. New customers: with no history the blend falls back on popularity-like signals and gains; the segment is tiny, so the lift is noisy.

## Caveats
- The sample is SYNTHETIC: the numbers validate tooling only and say nothing about H&M.
- MAP at 12 is an offline proxy: no clicks, impressions or randomised tests, so no causal or uplift claim.
- Scores never add up or average across rows, segments or models; segments are compared with each other.
- Small segments give noisy lifts; read the customer count next to every lift.
- Caveat: synthetic sample: validates tooling, not H&M facts.
- Data through 2020-09-22.

## Next questions
- Fallback to popularity for lapsed customers: simulate offline first.
- Re-run after the next model run and compare `run_id`.
- Does the `55+` gap persist on a longer validation window?
