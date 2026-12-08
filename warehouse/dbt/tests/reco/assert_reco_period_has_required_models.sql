{{ config(tags=['reco']) }}
{# Every evaluation period has an overall row for both the 'blend' (served model) and the 'popularity' (baseline for the lift). #}
select p.period_label, m.model
from {{ ref('mart_reco_period') }} as p
cross join (select unnest(['blend', 'popularity']) as model) as m
left join {{ ref('mart_reco_metrics_period') }} as x
    on x.run_id = p.run_id and x.model = m.model and x.breakdown = '(All)'
group by p.period_label, m.model
having count(x.model) <> 1
