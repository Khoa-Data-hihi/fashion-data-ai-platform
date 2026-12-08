{{ config(tags=['reco']) }}
{# MAP@12, recall@12, coverage and repurchase share are fractions in [0, 1] (repurchase_share may be null when undefined); at least one customer is evaluated; lift is non-negative. #}
select run_id, model, breakdown, age_band, activity_level, customer_type
from {{ ref('mart_reco_metrics_period') }}
where map_at_12 is null or map_at_12 not between 0 and 1
   or recall_at_12 is null or recall_at_12 not between 0 and 1
   or coverage is null or coverage not between 0 and 1
   or repurchase_share not between 0 and 1
   or customers_evaluated is null or customers_evaluated <= 0
   or lift_vs_popularity_map < 0
