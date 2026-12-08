{{ config(tags=['reco']) }}
{# Every evaluation run has its own period label and sort key: two runs on the same window with different cutoffs must not collide
   (query_metrics / list_periods select periods by label). Returns the colliding labels / sort keys. #}
select 'period_label' as problem, period_label as value, count(*) as n
from {{ ref('mart_reco_period') }}
group by period_label
having count(*) > 1

union all
select 'period_sort', cast(period_sort as varchar), count(*)
from {{ ref('mart_reco_period') }}
group by period_sort
having count(*) > 1
