{{ config(tags=['customer']) }}
{# BR09: lapsed_customers of the '(All)' row = customers who purchased by period_end whose latest purchase on/before period_end
   is at least lapsed_window_days days before it (no purchase in (period_end - N, period_end]); recomputed from fact_sales_line.
   Checked for LTD, every month and the last ~14 weeks (lines x periods gets expensive at scale). #}
with checked as (
    select * from {{ ref('mart_customer_period') }}
    where period_type <> 'week' or period_end > cast('{{ var("as_of_date") }}' as date) - 100
),

last_purchase as (
    select p.period_type, p.period_label, p.period_end, l.customer_id, max(l.date_day) as last_date
    from checked as p
    inner join {{ ref('fact_sales_line') }} as l on l.date_day <= p.period_end
    group by p.period_type, p.period_label, p.period_end, l.customer_id
),

expected as (
    select period_type, period_label, count_if(last_date <= period_end - {{ var('lapsed_window_days') }}) as n
    from last_purchase
    group by period_type, period_label
)

select p.period_type, p.period_label, m.lapsed_customers, coalesce(e.n, 0) as expected
from checked as p
inner join {{ ref('mart_customer_metrics_period') }} as m
    on m.period_type = p.period_type and m.period_label = p.period_label and m.breakdown = '(All)'
left join expected as e on e.period_type = p.period_type and e.period_label = p.period_label
where m.lapsed_customers <> coalesce(e.n, 0)
