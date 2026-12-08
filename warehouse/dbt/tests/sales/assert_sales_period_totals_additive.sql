{{ config(tags=['sales']) }}
{# Additive measures: LTD '(All)' = sum of week '(All)' = sum of month '(All)' (sales, units, visits, online/store). #}
with total as (
    select period_type, sum(sales) as sales, sum(units) as units, sum(visits) as visits,
        sum(online_sales) as online_sales, sum(store_sales) as store_sales
    from {{ ref('mart_sales_metrics_period') }}
    where breakdown = '(All)'
    group by period_type
)

select 'ltd differs from ' || o.period_type as problem
from total as l
inner join total as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd'
  and (abs(l.sales - o.sales) > 1e-6 * greatest(1, abs(l.sales))
       or l.units <> o.units or l.visits <> o.visits
       or abs(l.online_sales - o.online_sales) > 1e-6 * greatest(1, abs(l.sales))
       or abs(l.store_sales - o.store_sales) > 1e-6 * greatest(1, abs(l.sales)))
