{{ config(tags=['sales']) }}
{# Tie-out of the period mart to fact_visit and fact_sales_line (returns a row per mismatch):
   - LTD '(All)' visits = count(*) of fact_visit; LTD '(All)' active_customers = distinct customers of fact_sales_line;
   - every month and week '(All)' visits = fact_visit rows whose date_day falls in the period. #}
with total as (
    select period_type, period_label, period_start, period_end, visits, active_customers
    from {{ ref('mart_sales_metrics_period') }}
    where breakdown = '(All)'
),

expected_ltd as (
    select
        (select count(*) from {{ ref('fact_visit') }}) as visits,
        (select count(distinct customer_id) from {{ ref('fact_sales_line') }}) as active_customers
),

ltd_problems as (
    select 'LTD visits <> fact_visit' as problem, t.period_label
    from total as t, expected_ltd as e
    where t.period_type = 'ltd' and t.visits <> e.visits
    union all
    select 'LTD active_customers <> distinct fact_sales_line customers', t.period_label
    from total as t, expected_ltd as e
    where t.period_type = 'ltd' and t.active_customers <> e.active_customers
),

period_problems as (
    select 'period visits <> fact_visit rows in period' as problem, t.period_label
    from total as t
    where t.period_type in ('month', 'week')
      and t.visits <> (
          select count(*) from {{ ref('fact_visit') }} as v
          where v.date_day between t.period_start and t.period_end
      )
)

select * from ltd_problems
union all
select * from period_problems
