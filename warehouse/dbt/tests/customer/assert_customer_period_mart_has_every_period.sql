{{ config(tags=['customer']) }}
{# Every period of mart_customer_period has exactly one '(All)' total row in the period mart, also periods without purchases. #}
select p.period_type, p.period_label
from {{ ref('mart_customer_period') }} as p
left join {{ ref('mart_customer_metrics_period') }} as m
    on m.period_type = p.period_type and m.period_label = p.period_label and m.breakdown = '(All)'
group by p.period_type, p.period_label
having count(m.period_label) <> 1
