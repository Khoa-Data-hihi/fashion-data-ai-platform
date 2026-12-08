{{ config(tags=['sales']) }}
{# active_customers / visits: '(All)' is <= the sum of the values in every period and dimension, and strictly < for at least one (index_group). Proves '(All)' is computed, not summed. #}
with sums as (
    select period_type, period_label, breakdown, sum(active_customers) as ac, sum(visits) as vi
    from {{ ref('mart_sales_metrics_period') }}
    where breakdown <> '(All)'
    group by period_type, period_label, breakdown
),

totals as (
    select period_type, period_label, active_customers as ac, visits as vi
    from {{ ref('mart_sales_metrics_period') }}
    where breakdown = '(All)'
)

select 'total exceeds sum of values' as problem, s.breakdown as detail, t.period_label
from totals as t
inner join sums as s using (period_type, period_label)
where t.ac > s.ac or t.vi > s.vi

union all
select 'never strictly smaller: (All) looks like a sum', 'index_group', 'any'
where not exists (
    select 1 from totals as t inner join sums as s using (period_type, period_label)
    where s.breakdown = 'index_group' and t.ac < s.ac
)
