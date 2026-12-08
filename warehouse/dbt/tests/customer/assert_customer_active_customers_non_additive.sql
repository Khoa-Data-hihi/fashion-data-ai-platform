{{ config(tags=['customer']) }}
{# Distinct-customer measures are NOT additive across periods: LTD < sum of weeks and < sum of months for active_customers and
   active_customers_90d (customers are active in many periods). new_customers IS additive across periods (a customer is new once):
   sum over months = LTD, exact tie. #}
with t as (
    select period_type, sum(active_customers) as ac, sum(active_customers_90d) as a90, sum(new_customers) as nc, sum(new_customers_unreported) as nu
    from {{ ref('mart_customer_metrics_period') }}
    where breakdown = '(All)'
    group by period_type
)

select 'active_customers: LTD is not smaller than sum of ' || o.period_type as problem
from t as l inner join t as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd' and l.ac >= o.ac
union all
select 'active_customers_90d: LTD is not smaller than sum of ' || o.period_type
from t as l inner join t as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd' and l.a90 >= o.a90
union all
select 'new_customers (or unreported) not additive across ' || o.period_type
from t as l inner join t as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd' and (l.nc <> o.nc or l.nu <> o.nu)
