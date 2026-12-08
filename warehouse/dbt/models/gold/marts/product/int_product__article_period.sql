{{ config(materialized='ephemeral') }}
{# Helper: one row per article x period (ltd, week, month) with sales and units, plus the article's dimension values and
   launch facts (BR08). Lines are aggregated BEFORE joining dim_article, so the join is small. #}
{% set keys = period_keys() %}
with lines as (
    select
        article_id, price,
        {{ iso_week_start('date_day') }} as week_start,
        cast(date_trunc('month', date_day) as date) as month_start
    from {{ ref('fact_sales_line') }}
),

ap as (
{%- for ptype, key in keys.items() %}
    select '{{ ptype }}' as period_type, {{ key }} as period_start, article_id, sum(price) as sales, count(*) as units
    from lines
    group by {{ key }}, article_id
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
)

select
    ap.period_type, ap.period_start, ap.article_id, ap.sales, ap.units,
    a.first_sale_date,
    coalesce(a.is_launch_censored, false) as is_launch_censored,
    coalesce(a.index_group_name, '(unknown)') as index_group,
    coalesce(a.product_type_name, '(unknown)') as product_type,
    coalesce(a.garment_group_name, '(unknown)') as garment_group,
    coalesce(a.colour_group_name, '(unknown)') as colour_group,
    coalesce(a.department_name, '(unknown)') as department
from ap
left join {{ ref('dim_article') }} as a on ap.article_id = a.article_id
