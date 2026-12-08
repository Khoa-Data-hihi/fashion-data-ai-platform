{{ config(tags=['reco']) }}
{# Every model's '(All)' row equals the 'overall' segment of reco.reco_eval (both directions, so no row is lost or invented). #}
with expected as (
    select run_id, model, customers, map_at_12, recall_at_12, coverage, repurchase_share
    from {{ source('reco', 'reco_eval') }}
    where segment_type = 'overall'
),

actual as (
    select run_id, model, customers_evaluated, map_at_12, recall_at_12, coverage, repurchase_share
    from {{ ref('mart_reco_metrics_period') }}
    where breakdown = '(All)'
)

select coalesce(e.run_id, a.run_id) as run_id, coalesce(e.model, a.model) as model
from expected as e
full join actual as a on a.run_id = e.run_id and a.model = e.model
where e.run_id is null or a.run_id is null
   or e.customers <> a.customers_evaluated
   or e.map_at_12 is distinct from a.map_at_12
   or e.recall_at_12 is distinct from a.recall_at_12
   or e.coverage is distinct from a.coverage
   or e.repurchase_share is distinct from a.repurchase_share
