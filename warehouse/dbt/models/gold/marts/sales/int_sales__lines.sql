{{ config(materialized='ephemeral') }}
{# Helper (perf, Phase 2 scale test): visit_key and customer_id are narrowed to 128-bit md5 numbers (16 bytes instead of 32/64-char strings)
   so the 27 distinct-count aggregations of mart_sales_metrics_period fit in memory. Exact for practical purposes (md5 collisions ~2^-64). #}
{# Helper: sales lines with the eight dimension values attached. Unknown or missing values become '(unknown)'. #}
select
    l.date_day,
    l.iso_week_start as week_start,
    l.month_start,
    md5_number(l.visit_key) as visit_id,
    md5_number(l.customer_id) as customer_hash,
    l.price,
    l.is_online,
    l.is_store,
    coalesce(a.index_group_name, '(unknown)') as index_group,
    coalesce(a.product_group_name, '(unknown)') as product_group,
    coalesce(a.garment_group_name, '(unknown)') as garment_group,
    coalesce(a.department_name, '(unknown)') as department,
    coalesce(a.colour_group_name, '(unknown)') as colour_group,
    coalesce(l.sales_channel, '(unknown)') as sales_channel,
    coalesce(c.age_band, 'Unknown') as age_band,
    coalesce(c.club_member_status, '(unknown)') as club_member_status
from {{ ref('fact_sales_line') }} as l
left join {{ ref('dim_article') }} as a on l.article_id = a.article_id
left join {{ ref('dim_customer') }} as c on l.customer_id = c.customer_id
