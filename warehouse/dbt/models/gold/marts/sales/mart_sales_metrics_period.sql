{#
  One row per period x grid row. Grid = ONE total row (breakdown '(All)', all dimensions '(All)') plus, for each
  dimension, one row per value of that dimension with the other dimensions '(All)'. Every row is computed from the
  base lines (int_sales__lines) directly: distinct counts are never summed from other rows.

  Performance (measured in the Phase 2 scale test, see warehouse/dbt/README.md): lines are pre-aggregated ONCE to the visit
  grain (visit_base) and, for the five product dimensions, to visit x value (vd_<dimension>). A visit is one customer
  on one day in one channel (BR04), so it lies in exactly one week and one month and has one channel, age band and
  club status: visits = count(*) of those pre-aggregated rows (exact, no distinct set needed). Only active_customers
  needs count(distinct customer).
#}
{% set dims = sales_dimensions() %}
{% set visit_dims = ['sales_channel', 'age_band', 'club_member_status'] %}
{% set product_dims = dims | reject('in', visit_dims) | list %}
{% set period_keys = {'ltd': "cast('" ~ var('data_start_date') ~ "' as date)", 'week': 'week_start', 'month': 'month_start'} %}
with lines as (
    select * from {{ ref('int_sales__lines') }}
),

visit_base as (
    select
        visit_id,
        any_value(customer_hash) as customer_hash,
        any_value(week_start) as week_start,
        any_value(month_start) as month_start,
        {%- for d in visit_dims %}
        any_value({{ d }}) as {{ d }},
        {%- endfor %}
        sum(price) as sales,
        count(*) as units,
        sum(price) filter (where is_online) as online_sales,
        sum(price) filter (where is_store) as store_sales
    from lines
    group by visit_id
),

{% for d in product_dims -%}
vd_{{ d }} as (
    select
        visit_id,
        any_value(customer_hash) as customer_hash,
        any_value(week_start) as week_start,
        any_value(month_start) as month_start,
        {{ d }},
        sum(price) as sales,
        count(*) as units,
        sum(price) filter (where is_online) as online_sales,
        sum(price) filter (where is_store) as store_sales
    from lines
    group by visit_id, {{ d }}
),

{% endfor -%}
{% set combos = [] %}
{%- for ptype, key in period_keys.items() %}{% for grid in [none] + dims %}{% do combos.append((ptype, key, grid)) %}{% endfor %}{% endfor %}
agg as (
{%- for ptype, key, grid in combos %}
    select
        '{{ ptype }}' as period_type,
        {{ key }} as period_start,
        '{{ grid if grid else "(All)" }}' as breakdown,
        {%- for d in dims %}
        {% if d == grid %}{{ d }}{% else %}'(All)'{% endif %} as {{ d }},
        {%- endfor %}
        sum(sales) as sales,
        cast(sum(units) as bigint) as units,
        count(*) as visits,
        count(distinct customer_hash) as active_customers,
        coalesce(sum(online_sales), 0.0) as online_sales,
        coalesce(sum(store_sales), 0.0) as store_sales
    from {{ 'visit_base' if (grid is none or grid in visit_dims) else 'vd_' ~ grid }}
    group by {{ key }}{% if grid %}, {{ grid }}{% endif %}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
)

select
    p.period_type,
    p.period_label,
    p.period_sort,
    p.period_start,
    p.period_end,
    p.is_partial,
    p.data_through,
    a.breakdown,
    {%- for d in dims %}
    a.{{ d }},
    {%- endfor %}
    a.sales,
    a.units,
    a.visits,
    a.active_customers,
    a.online_sales,
    a.store_sales
from agg as a
inner join {{ ref('mart_sales_period') }} as p
    on a.period_type = p.period_type and a.period_start = p.period_start
where a.breakdown <> '(All)'

union all

{# Total row for EVERY period of the catalogue, also periods without sales (measures 0). #}
select
    p.period_type,
    p.period_label,
    p.period_sort,
    p.period_start,
    p.period_end,
    p.is_partial,
    p.data_through,
    '(All)' as breakdown,
    {%- for d in dims %}
    '(All)' as {{ d }},
    {%- endfor %}
    coalesce(a.sales, 0.0) as sales,
    coalesce(a.units, 0) as units,
    coalesce(a.visits, 0) as visits,
    coalesce(a.active_customers, 0) as active_customers,
    coalesce(a.online_sales, 0.0) as online_sales,
    coalesce(a.store_sales, 0.0) as store_sales
from {{ ref('mart_sales_period') }} as p
left join agg as a
    on a.period_type = p.period_type and a.period_start = p.period_start and a.breakdown = '(All)'
