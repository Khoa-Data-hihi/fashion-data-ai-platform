{{ config(tags=['customer']) }}
{# BR10: repeat_customers = active customers with >= min_visits_for_repeat VISITS (BR04, not rows) in the period; recomputed from
   fact_visit for every period. Also repeat_customers <= active_customers on every row. #}
with per_customer as (
    select p.period_type, p.period_label, v.customer_id, count(*) as n_visits
    from {{ ref('mart_customer_period') }} as p
    inner join {{ ref('fact_visit') }} as v on v.date_day between p.period_start and p.period_end
    group by p.period_type, p.period_label, v.customer_id
),

expected as (
    select period_type, period_label, count_if(n_visits >= {{ var('min_visits_for_repeat') }}) as n
    from per_customer
    group by period_type, period_label
)

select m.period_type, m.period_label, m.repeat_customers as actual, coalesce(e.n, 0) as expected
from {{ ref('mart_customer_metrics_period') }} as m
left join expected as e on e.period_type = m.period_type and e.period_label = m.period_label
where m.breakdown = '(All)' and m.repeat_customers <> coalesce(e.n, 0)

union all
select period_type, period_label, repeat_customers, active_customers
from {{ ref('mart_customer_metrics_period') }}
where repeat_customers > active_customers
