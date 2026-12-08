{{ config(tags=['reco']) }}
{#
  Period catalogue of the reco domain: ONE row per evaluation run (period_type 'validation_window'). The validation window
  of a run is [validation_start, validation_end]; the training data ends at the run's cutoff_date. Reads only the
  Python-built table reco.reco_eval (+ reco.reco_runs for data_through); on a warehouse without reco results it is empty.
  The label includes the cutoff ('2020-09-16..2020-09-22 (cutoff 2020-09-15)') and period_sort = validation_end as yyyymmdd * 100
  + days from cutoff to validation_end (0..99), so two runs on the same window with different cutoffs never share a label or sort key.
#}
select
    cast('validation_window' as varchar) as period_type,
    cast(strftime(e.validation_start, '%Y-%m-%d') || '..' || strftime(e.validation_end, '%Y-%m-%d')
         || ' (cutoff ' || strftime(e.cutoff_date, '%Y-%m-%d') || ')' as varchar) as period_label,
    cast(strftime(e.validation_end, '%Y%m%d') as integer) * 100
         + cast(least(99, greatest(0, date_diff('day', e.cutoff_date, e.validation_end))) as integer) as period_sort,
    e.validation_start as period_start,
    e.validation_end as period_end,
    false as is_partial,
    coalesce(min(r.as_of_date), cast('{{ var("as_of_date") }}' as date)) as data_through,
    e.run_id,
    e.cutoff_date
from {{ source('reco', 'reco_eval') }} as e
left join {{ source('reco', 'reco_runs') }} as r on r.run_id = e.run_id
group by e.run_id, e.validation_start, e.validation_end, e.cutoff_date
