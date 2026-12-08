{{ config(tags=['reco']) }}
{#
  One row per evaluation run (period) x model x breakdown. breakdown '(All)' = the model's overall row (reco_eval
  segment_type 'overall'); otherwise breakdown = segment_type (age_band | activity_level | customer_type) with the
  segment value in its own column and the other two dimension columns '(All)'. There is no cross-model total row: the
  measures are non-additive (MAP, recall, coverage, repurchase share are computed in Python by reco.evaluate).
  lift_vs_popularity_map = map_at_12 / map_at_12 of the 'popularity' model in the same period, breakdown and segment
  (null when that is 0 or missing; exactly 1 for popularity itself). Pure SELECT from the source; nothing is aggregated.
#}
with e as (
    select
        run_id, model, segment_type, segment, customers, map_at_12, recall_at_12, coverage, repurchase_share
    from {{ source('reco', 'reco_eval') }}
),

lifted as (
    select
        *,
        map_at_12 / nullif(max(case when model = 'popularity' then map_at_12 end) over (partition by run_id, segment_type, segment), 0)
            as lift_vs_popularity_map
    from e
)

select
    p.period_type,
    p.period_label,
    p.period_sort,
    p.period_start,
    p.period_end,
    p.is_partial,
    p.data_through,
    p.run_id,
    l.model,
    case when l.segment_type = 'overall' then '(All)' else l.segment_type end as breakdown,
    case when l.segment_type = 'age_band' then l.segment else '(All)' end as age_band,
    case when l.segment_type = 'activity_level' then l.segment else '(All)' end as activity_level,
    case when l.segment_type = 'customer_type' then l.segment else '(All)' end as customer_type,
    cast(l.customers as bigint) as customers_evaluated,
    cast(l.map_at_12 as double) as map_at_12,
    cast(l.recall_at_12 as double) as recall_at_12,
    cast(l.coverage as double) as coverage,
    cast(l.repurchase_share as double) as repurchase_share,
    cast(l.lift_vs_popularity_map as double) as lift_vs_popularity_map
from lifted as l
inner join {{ ref('mart_reco_period') }} as p on p.run_id = l.run_id
