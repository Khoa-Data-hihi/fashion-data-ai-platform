{#
  Period catalogue shared by the sales, customer and product marts: LTD, every ISO week and every calendar month between data_start_date and
  as_of_date. Returns the SELECT text; models wrap it as `{{ period_catalogue() }}`.
#}
{% macro period_catalogue() %}
{% set asof = "cast('" ~ var('as_of_date') ~ "' as date)" %}
{% set dstart = "cast('" ~ var('data_start_date') ~ "' as date)" %}
with weeks as (
    select
        'week' as period_type,
        iso_week_label as period_label,
        cast(iso_year * 100 + iso_week as integer) as period_sort,
        week_start as period_start,
        least(week_end, {{ asof }}) as period_end,
        (week_end > {{ asof }} or week_start < {{ dstart }}) as is_partial
    from {{ ref('dim_date') }}
    qualify row_number() over (partition by iso_week_label order by date_day) = 1
),

months as (
    select
        'month' as period_type,
        month_label as period_label,
        cast(year(month_start) * 100 + month(month_start) as integer) as period_sort,
        month_start as period_start,
        least(cast(month_start + interval 1 month - interval 1 day as date), {{ asof }}) as period_end,
        (cast(month_start + interval 1 month - interval 1 day as date) > {{ asof }} or month_start < {{ dstart }}) as is_partial
    from {{ ref('dim_date') }}
    qualify row_number() over (partition by month_label order by date_day) = 1
),

ltd as (
    select
        'ltd' as period_type,
        'LTD' as period_label,
        0 as period_sort,
        {{ dstart }} as period_start,
        {{ asof }} as period_end,
        false as is_partial
)

select *, {{ asof }} as data_through
from (
    select * from ltd
    union all select * from weeks
    union all select * from months
)
{% endmacro %}

{# Period start expression per period type, as used by the customer and product period marts. #}
{% macro period_keys() -%}
    {{ return({'ltd': "cast('" ~ var('data_start_date') ~ "' as date)", 'week': 'week_start', 'month': 'month_start'}) }}
{%- endmacro %}

{% macro customer_dimensions() -%}
    {{ return(['age_band', 'club_member_status', 'fashion_news_frequency', 'preferred_channel']) }}
{%- endmacro %}

{% macro product_dimensions() -%}
    {{ return(['index_group', 'product_type', 'garment_group', 'colour_group', 'department']) }}
{%- endmacro %}
