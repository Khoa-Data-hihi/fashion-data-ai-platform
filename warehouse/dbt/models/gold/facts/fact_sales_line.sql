{# One row per silver.transactions row (one unit sold). NO dedup, NO filter: rows and SUM(price) reconcile to silver. #}
select
    t_dat as date_day,
    customer_id,
    article_id,
    price,
    sales_channel,
    coalesce(sales_channel = 'Online', false) as is_online,
    coalesce(sales_channel = 'Store', false) as is_store,
    {{ iso_week_start('t_dat') }} as iso_week_start,
    cast(date_trunc('month', t_dat) as date) as month_start,
    md5(customer_id || '|' || cast(t_dat as varchar) || '|' || coalesce(sales_channel, '(unknown)')) as visit_key
from {{ ref('transactions') }}
