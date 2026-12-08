{{ config(tags=['customer']) }}
{# BR02: active_customers_90d of the '(All)' row = distinct customers with a purchase in (period_end - active_window_days, period_end],
   recomputed from fact_sales_line. Checked for LTD, every month and the last ~14 weeks (lines x periods gets expensive at scale). #}
with checked as (
    select * from {{ ref('mart_customer_period') }}
    where period_type <> 'week' or period_end > cast('{{ var("as_of_date") }}' as date) - 100
),

expected as (
    select p.period_type, p.period_label, count(distinct l.customer_id) as n
    from checked as p
    inner join {{ ref('fact_sales_line') }} as l
        on l.date_day <= p.period_end and l.date_day > p.period_end - {{ var('active_window_days') }}
    group by p.period_type, p.period_label
)

select p.period_type, p.period_label, m.active_customers_90d, coalesce(e.n, 0) as expected
from checked as p
inner join {{ ref('mart_customer_metrics_period') }} as m
    on m.period_type = p.period_type and m.period_label = p.period_label and m.breakdown = '(All)'
left join expected as e on e.period_type = p.period_type and e.period_label = p.period_label
where m.active_customers_90d <> coalesce(e.n, 0)
