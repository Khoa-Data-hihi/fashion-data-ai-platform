{{ config(tags=['sales']) }}
{# One row per period x grid row: key (period_type, period_label, 8 dimension values) is unique; each breakdown has exactly its own dimension split. #}
select period_type, period_label, {{ sales_dimensions() | join(', ') }}, count(*) as n
from {{ ref('mart_sales_metrics_period') }}
group by period_type, period_label, {{ sales_dimensions() | join(', ') }}
having count(*) > 1

union all
select period_type, period_label, {{ sales_dimensions() | join(', ') }}, 0
from {{ ref('mart_sales_metrics_period') }}
where (breakdown = '(All)' and not ({% for d in sales_dimensions() %}{{ d }} = '(All)'{{ ' and ' if not loop.last }}{% endfor %}))
{% for d in sales_dimensions() %}
   or (breakdown = '{{ d }}' and {{ d }} = '(All)')
   or (breakdown = '{{ d }}' and ({% for o in sales_dimensions() if o != d %}{{ o }} <> '(All)'{{ ' or ' if not loop.last }}{% endfor %}))
{% endfor %}
