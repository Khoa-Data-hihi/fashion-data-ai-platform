{#
  EXTRA table (not part of the four-mart contract): first-purchase cohorts. cohort_month = month of the customer's first
  purchase, only reportable cohorts (BR03: first purchase on/after new_customer_start_date). One row per cohort x
  months_since_first (0 = the cohort month ... up to the as-of month), zero-activity months included.
  Retention = active_customers / cohort_size, computed at query time. Not summable across cohorts for active_customers
  of different calendar months; cohort_size repeats on every row of a cohort (never sum it over months_since_first).
#}
{% set asof = "cast('" ~ var('as_of_date') ~ "' as date)" %}
with cohorts as (
    select cohort_month, count(*) as cohort_size
    from {{ ref('int_customer__profile') }}
    where is_new_customer_reportable
    group by cohort_month
),

months_since as (
    select unnest(generate_series(0, datediff('month', cast('{{ var("data_start_date") }}' as date), {{ asof }}))) as k
),

activity as (
    select
        p.cohort_month,
        datediff('month', p.cohort_month, v.month_start) as months_since_first,
        count(distinct v.customer_hash) as active_customers,
        sum(v.sales) as sales
    from {{ ref('int_customer__visits') }} as v
    inner join {{ ref('int_customer__profile') }} as p on v.customer_hash = p.customer_hash
    where p.is_new_customer_reportable
    group by p.cohort_month, datediff('month', p.cohort_month, v.month_start)
)

select
    c.cohort_month,
    cast(m.k as integer) as months_since_first,
    c.cohort_size,
    cast(coalesce(a.active_customers, 0) as bigint) as active_customers,
    coalesce(a.sales, 0.0) as sales,
    cast(c.cohort_month + to_months(cast(m.k + 1 as integer)) - interval 1 day as date) > {{ asof }} as is_partial
from cohorts as c
inner join months_since as m on c.cohort_month + to_months(cast(m.k as integer)) <= {{ asof }}
left join activity as a on a.cohort_month = c.cohort_month and a.months_since_first = m.k
