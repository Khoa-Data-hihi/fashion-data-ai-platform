{{ config(materialized='ephemeral') }}
{# Helper: one row per visit (BR04: customer x day x channel) with the period keys and a hashed customer key (128-bit md5, as in int_sales__lines). #}
select
    md5_number(customer_id) as customer_hash,
    date_day,
    {{ iso_week_start('date_day') }} as week_start,
    cast(date_trunc('month', date_day) as date) as month_start,
    coalesce(sales_channel = 'Store', false) as is_store,
    coalesce(sales_channel = 'Online', false) as is_online,
    sales,
    lines as units
from {{ ref('fact_visit') }}
