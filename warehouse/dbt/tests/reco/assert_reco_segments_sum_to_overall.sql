{{ config(tags=['reco']) }}
{# The segments of each segment_type (age_band, activity_level, customer_type) are mutually exclusive and cover every evaluated
   customer, so per run x model their customers_evaluated sum to the '(All)' row. #}
with overall as (
    select run_id, model, customers_evaluated from {{ ref('mart_reco_metrics_period') }} where breakdown = '(All)'
),

seg as (
    select run_id, model, breakdown, sum(customers_evaluated) as customers_evaluated
    from {{ ref('mart_reco_metrics_period') }}
    where breakdown <> '(All)'
    group by run_id, model, breakdown
)

select s.run_id, s.model, s.breakdown, s.customers_evaluated, o.customers_evaluated as overall_customers
from seg as s
left join overall as o on o.run_id = s.run_id and o.model = s.model
where o.customers_evaluated is null or s.customers_evaluated <> o.customers_evaluated
