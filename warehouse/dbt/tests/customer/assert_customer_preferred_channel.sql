{{ config(tags=['customer']) }}
{# preferred_channel rule recomputed from fact_visit (store-visit share vs the preferred_channel_both_min / _max vars):
   LTD active customers per value must match the mart. #}
with per_customer as (
    select customer_id, count_if(sales_channel = 'Store') * 1.0 / count(*) as store_share
    from {{ ref('fact_visit') }}
    group by customer_id
),

expected as (
    select
        case when store_share > {{ var('preferred_channel_both_max') }} then 'store'
             when store_share < {{ var('preferred_channel_both_min') }} then 'online'
             else 'both' end as preferred_channel,
        count(*) as n
    from per_customer
    group by 1
)

select m.preferred_channel, m.active_customers, coalesce(e.n, 0) as expected
from {{ ref('mart_customer_metrics_period') }} as m
left join expected as e on e.preferred_channel = m.preferred_channel
where m.period_type = 'ltd' and m.breakdown = 'preferred_channel' and m.active_customers <> coalesce(e.n, 0)
