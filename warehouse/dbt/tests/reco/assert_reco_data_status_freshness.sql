{{ config(tags=['reco']) }}
{# The three reco tables are listed; no table reports data after the frozen as_of_date; when evaluation results exist the latest
   validation window ends on as_of_date (otherwise the results are stale and reco.evaluate must be re-run). #}
select source, as_of_date, row_count
from {{ ref('mart_reco_data_status') }}
where as_of_date > cast('{{ var("as_of_date") }}' as date)
   or (source = 'reco_eval' and row_count > 0 and as_of_date <> cast('{{ var("as_of_date") }}' as date))
   or (row_count > 0 and latest_at is null)

union all
select 'missing source ' || s.source, null, null
from (select unnest(['reco_eval', 'reco_predictions', 'reco_runs']) as source) as s
where s.source not in (select source from {{ ref('mart_reco_data_status') }})
