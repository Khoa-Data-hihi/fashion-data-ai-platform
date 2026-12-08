{{ config(tags=['customer']) }}
{# Key (period_type, period_label, 4 dimension values) is unique; each breakdown splits exactly its own dimension. #}
select period_type, period_label, {{ customer_dimensions() | join(', ') }}, count(*) as n
from {{ ref('mart_customer_metrics_period') }}
group by period_type, period_label, {{ customer_dimensions() | join(', ') }}
having count(*) > 1

union all
select period_type, period_label, {{ customer_dimensions() | join(', ') }}, 0
from {{ ref('mart_customer_metrics_period') }}
where (breakdown = '(All)' and not ({% for d in customer_dimensions() %}{{ d }} = '(All)'{{ ' and ' if not loop.last }}{% endfor %}))
{% for d in customer_dimensions() %}
   or (breakdown = '{{ d }}' and {{ d }} = '(All)')
   or (breakdown = '{{ d }}' and ({% for o in customer_dimensions() if o != d %}{{ o }} <> '(All)'{{ ' or ' if not loop.last }}{% endfor %}))
{% endfor %}
