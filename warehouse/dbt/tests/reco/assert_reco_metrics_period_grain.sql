{{ config(tags=['reco']) }}
{# Key (run_id, model, breakdown, 3 dimension values) is unique; each breakdown splits exactly its own dimension. #}
{% set dims = ['age_band', 'activity_level', 'customer_type'] %}
select run_id, model, breakdown, {{ dims | join(', ') }}, count(*) as n
from {{ ref('mart_reco_metrics_period') }}
group by run_id, model, breakdown, {{ dims | join(', ') }}
having count(*) > 1

union all
select run_id, model, breakdown, {{ dims | join(', ') }}, 0
from {{ ref('mart_reco_metrics_period') }}
where (breakdown = '(All)' and not ({% for d in dims %}{{ d }} = '(All)'{{ ' and ' if not loop.last }}{% endfor %}))
{% for d in dims %}
   or (breakdown = '{{ d }}' and {{ d }} = '(All)')
   or (breakdown = '{{ d }}' and ({% for o in dims if o != d %}{{ o }} <> '(All)'{{ ' or ' if not loop.last }}{% endfor %}))
{% endfor %}
   or breakdown not in ('(All)'{% for d in dims %}, '{{ d }}'{% endfor %})
