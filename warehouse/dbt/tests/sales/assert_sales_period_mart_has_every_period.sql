{{ config(tags=['sales']) }}
{# Every period of mart_sales_period has exactly one '(All)' total row in the period mart, also periods without sales. #}
select p.period_type, p.period_label
from {{ ref('mart_sales_period') }} as p
left join {{ ref('mart_sales_metrics_period') }} as m
    on m.period_type = p.period_type and m.period_label = p.period_label and m.breakdown = '(All)'
group by p.period_type, p.period_label
having count(m.period_label) <> 1
