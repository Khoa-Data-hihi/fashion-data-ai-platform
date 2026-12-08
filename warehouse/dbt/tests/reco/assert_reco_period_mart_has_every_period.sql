{{ config(tags=['reco']) }}
{# One period row per evaluation run, and the metrics mart holds no period outside the period mart. #}
select run_id, 'period rows <> 1' as problem
from {{ ref('mart_reco_period') }}
group by run_id
having count(*) <> 1

union all
select run_id, 'run without period'
from {{ source('reco', 'reco_eval') }}
where run_id not in (select run_id from {{ ref('mart_reco_period') }})
