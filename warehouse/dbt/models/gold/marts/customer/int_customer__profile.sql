{{ config(materialized='ephemeral') }}
{#
  Helper: one row per customer WITH at least one purchase (customers without purchases are in no customer measure).
  Attributes are per customer, so every customer lies in exactly one value of each dimension.
  preferred_channel: from the customer's visit counts (BR04) over the WHOLE data, share_store = store visits / (store + online):
  share_store between preferred_channel_both_min and preferred_channel_both_max (inclusive) -> 'both';
  above the band -> 'store'; below it -> 'online'. Looks at the whole history, so it is a static customer trait, not "as of period".
#}
with per_customer as (
    select
        customer_id,
        min(date_day) as first_purchase_date,
        count_if(sales_channel = 'Store') as store_visits,
        count_if(sales_channel = 'Online') as online_visits
    from {{ ref('fact_visit') }}
    group by customer_id
)

select
    md5_number(p.customer_id) as customer_hash,
    p.first_purchase_date,
    cast(date_trunc('month', p.first_purchase_date) as date) as cohort_month,
    coalesce(c.is_new_customer_reportable, p.first_purchase_date >= cast('{{ var("new_customer_start_date") }}' as date)) as is_new_customer_reportable,
    coalesce(c.age_band, 'Unknown') as age_band,
    coalesce(c.club_member_status, '(unknown)') as club_member_status,
    coalesce(c.fashion_news_frequency, '(unknown)') as fashion_news_frequency,
    case
        when p.store_visits + p.online_visits = 0 then '(unknown)'
        when p.store_visits * 1.0 / (p.store_visits + p.online_visits) > {{ var('preferred_channel_both_max') }} then 'store'
        when p.store_visits * 1.0 / (p.store_visits + p.online_visits) < {{ var('preferred_channel_both_min') }} then 'online'
        else 'both'
    end as preferred_channel
from per_customer as p
left join {{ ref('dim_customer') }} as c on p.customer_id = c.customer_id
