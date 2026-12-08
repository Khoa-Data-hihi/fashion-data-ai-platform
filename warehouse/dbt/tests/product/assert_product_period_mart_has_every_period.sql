{{ config(tags=['product']) }}
{# Every period of mart_product_period has exactly one '(All)' total row in the period mart, also periods without purchases. #}
select p.period_type, p.period_label
from {{ ref('mart_product_period') }} as p
left join {{ ref('mart_product_metrics_period') }} as m
    on m.period_type = p.period_type and m.period_label = p.period_label and m.breakdown = '(All)'
group by p.period_type, p.period_label
having count(m.period_label) <> 1
