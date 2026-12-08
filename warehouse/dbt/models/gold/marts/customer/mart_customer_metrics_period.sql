{#
  One row per period x grid row. Grid = ONE total row (breakdown '(All)', all dimensions '(All)') plus, for each of the
  four customer dimensions, one row per value with the other dimensions '(All)'. Every row is computed from the base
  visits (int_customer__visits) and the customer profile, never by summing other rows.

  Each customer has exactly ONE value per dimension, so every count here adds up across the values of one dimension
  (exact tie to '(All)'); the non-additivity is across PERIODS (a customer is active in many weeks).

  Three sources are stacked (union all) and summed per key; each measure is filled by exactly one source, the others give 0:
    A  customer x period activity     -> active, new, new_unreported, returning, repeat, channel mix, sales, visits
    B  last purchase <= period_end    -> active_customers_90d (BR02) and minus the customers still inside the lapsed window
    C  first purchase <= period_end   -> plus every customer who ever purchased by period_end  (lapsed = C - B, BR09)
  Windows are (period_end - N days, period_end], N = active_window_days / lapsed_window_days, rolling and independent of the period.
#}
{% set dims = customer_dimensions() %}
{% set grids = [none] + dims %}
{% set keys = period_keys() %}
{% set win = [var('active_window_days'), var('lapsed_window_days')] | max %}
{% set measures = ['active_customers', 'new_customers', 'new_customers_unreported', 'returning_customers', 'repeat_customers',
                   'active_customers_90d', 'lapsed_customers', 'omnichannel_customers', 'store_only_customers',
                   'online_only_customers', 'visits'] %}
with profile as (
    select * from {{ ref('int_customer__profile') }}
),

visits as (
    select * from {{ ref('int_customer__visits') }}
),

periods as (
    select period_type, period_start, period_end from {{ ref('mart_customer_period') }}
),

{# customer x period activity, one group-by per period type #}
cp as (
{%- for ptype, key in keys.items() %}
    select
        '{{ ptype }}' as period_type,
        {{ key }} as period_start,
        customer_hash,
        count(*) as n_visits,
        count_if(is_store) as store_visits,
        count_if(is_online) as online_visits,
        sum(sales) as sales
    from visits
    group by {{ key }}, customer_hash
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
),

cpj as (
    select
        cp.period_type, cp.period_start, p.period_end, cp.n_visits, cp.store_visits, cp.online_visits, cp.sales,
        f.first_purchase_date, f.is_new_customer_reportable,
        {%- for d in dims %}
        f.{{ d }}{{ ',' if not loop.last }}
        {%- endfor %}
    from cp
    inner join profile as f on cp.customer_hash = f.customer_hash
    inner join periods as p on cp.period_type = p.period_type and cp.period_start = p.period_start
),

{# distinct purchase days per customer, then the rolling window: last purchase day <= period_end inside the longest window #}
cd as (
    select distinct customer_hash, date_day from visits
),

recent as (
    select p.period_type, p.period_start, p.period_end, cd.customer_hash, max(cd.date_day) as last_date
    from cd
    inner join periods as p on cd.date_day <= p.period_end and cd.date_day > p.period_end - {{ win }}
    group by p.period_type, p.period_start, p.period_end, cd.customer_hash
),

recentj as (
    select
        r.period_type, r.period_start, r.period_end, r.last_date,
        {%- for d in dims %}
        f.{{ d }}{{ ',' if not loop.last }}
        {%- endfor %}
    from recent as r
    inner join profile as f on r.customer_hash = f.customer_hash
),

{# customers per first purchase day x dimensions (tiny), for "ever purchased by period_end" #}
first_days as (
    select first_purchase_date,
        {%- for d in dims %}
        {{ d }},
        {%- endfor %}
        count(*) as n
    from profile
    group by first_purchase_date{% for d in dims %}, {{ d }}{% endfor %}
),

src_a as (
{%- for grid in grids %}
    select
        period_type, period_start, '{{ grid if grid else "(All)" }}' as breakdown,
        {%- for d in dims %}
        {% if d == grid %}{{ d }}{% else %}'(All)'{% endif %} as {{ d }},
        {%- endfor %}
        count(*) as active_customers,
        count_if(first_purchase_date >= period_start and first_purchase_date <= period_end and is_new_customer_reportable) as new_customers,
        count_if(first_purchase_date >= period_start and first_purchase_date <= period_end and not is_new_customer_reportable) as new_customers_unreported,
        count_if(first_purchase_date < period_start) as returning_customers,
        count_if(n_visits >= {{ var('min_visits_for_repeat') }}) as repeat_customers,
        0 as active_customers_90d,
        0 as lapsed_customers,
        count_if(store_visits > 0 and online_visits > 0) as omnichannel_customers,
        count_if(store_visits > 0 and online_visits = 0) as store_only_customers,
        count_if(online_visits > 0 and store_visits = 0) as online_only_customers,
        sum(n_visits) as visits,
        sum(sales) as sales
    from cpj
    group by period_type, period_start{% if grid %}, {{ grid }}{% endif %}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
),

src_b as (
{%- for grid in grids %}
    select
        period_type, period_start, '{{ grid if grid else "(All)" }}' as breakdown,
        {%- for d in dims %}
        {% if d == grid %}{{ d }}{% else %}'(All)'{% endif %} as {{ d }},
        {%- endfor %}
        0 as active_customers, 0 as new_customers, 0 as new_customers_unreported, 0 as returning_customers, 0 as repeat_customers,
        count_if(last_date > period_end - {{ var('active_window_days') }}) as active_customers_90d,
        -count_if(last_date > period_end - {{ var('lapsed_window_days') }}) as lapsed_customers,
        0 as omnichannel_customers, 0 as store_only_customers, 0 as online_only_customers, 0 as visits, 0.0 as sales
    from recentj
    group by period_type, period_start{% if grid %}, {{ grid }}{% endif %}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
),

src_c as (
{%- for grid in grids %}
    select
        p.period_type, p.period_start, '{{ grid if grid else "(All)" }}' as breakdown,
        {%- for d in dims %}
        {% if d == grid %}f.{{ d }}{% else %}'(All)'{% endif %} as {{ d }},
        {%- endfor %}
        0 as active_customers, 0 as new_customers, 0 as new_customers_unreported, 0 as returning_customers, 0 as repeat_customers,
        0 as active_customers_90d,
        sum(f.n) as lapsed_customers,
        0 as omnichannel_customers, 0 as store_only_customers, 0 as online_only_customers, 0 as visits, 0.0 as sales
    from first_days as f
    inner join periods as p on f.first_purchase_date <= p.period_end
    group by p.period_type, p.period_start{% if grid %}, f.{{ grid }}{% endif %}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
),

agg as (
    select
        period_type, period_start, breakdown,
        {%- for d in dims %}
        {{ d }},
        {%- endfor %}
        {%- for m in measures %}
        cast(sum({{ m }}) as bigint) as {{ m }},
        {%- endfor %}
        sum(sales) as sales
    from (
        select * from src_a
        union all select * from src_b
        union all select * from src_c
    )
    group by period_type, period_start, breakdown{% for d in dims %}, {{ d }}{% endfor %}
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
    {%- for m in measures %}
    a.{{ m }},
    {%- endfor %}
    a.sales
from agg as a
inner join {{ ref('mart_customer_period') }} as p
    on a.period_type = p.period_type and a.period_start = p.period_start
where a.breakdown <> '(All)'

union all

{# Total row for EVERY period of the catalogue, also periods without purchases (measures 0). #}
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
    {%- for m in measures %}
    coalesce(a.{{ m }}, 0) as {{ m }},
    {%- endfor %}
    coalesce(a.sales, 0.0) as sales
from {{ ref('mart_customer_period') }} as p
left join agg as a
    on a.period_type = p.period_type and a.period_start = p.period_start and a.breakdown = '(All)'
