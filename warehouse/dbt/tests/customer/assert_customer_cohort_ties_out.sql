{{ config(tags=['customer']) }}
{# Cohort table ties to the period mart: sum of cohort_size at months_since_first = 0 equals LTD new_customers; at month 0 every
   cohort customer is active; cohort activity of a calendar month never exceeds the month's active customers; no cohort before the
   BR03 reporting start. #}
select 'cohort sizes differ from LTD new_customers' as problem, cast(sum(c.cohort_size) as varchar) as detail
from {{ ref('mart_customer_cohort') }} as c
where c.months_since_first = 0
having sum(c.cohort_size) <> (select new_customers from {{ ref('mart_customer_metrics_period') }} where period_type = 'ltd' and breakdown = '(All)')

union all
select 'month 0 activity differs from cohort size', cast(cohort_month as varchar)
from {{ ref('mart_customer_cohort') }}
where months_since_first = 0 and active_customers <> cohort_size

union all
select 'cohort active customers exceed the month total', m.period_label
from {{ ref('mart_customer_metrics_period') }} as m
inner join (
    select strftime(cohort_month + to_months(months_since_first), '%Y-%m') as period_label, sum(active_customers) as n
    from {{ ref('mart_customer_cohort') }}
    group by 1
) as c on c.period_label = m.period_label
where m.period_type = 'month' and m.breakdown = '(All)' and c.n > m.active_customers

union all
select 'cohort before the reporting start', cast(cohort_month as varchar)
from {{ ref('mart_customer_cohort') }}
where cohort_month < cast(date_trunc('month', cast('{{ var("new_customer_start_date") }}' as date)) as date)
union all
select 'cohort active customers exceed cohort size', cast(cohort_month as varchar)
from {{ ref('mart_customer_cohort') }}
where active_customers > cohort_size
