{{ config(tags=['reco']) }}
{# One row per Python-built reco table. latest_at = max evaluated_at (reco_eval), max created_at (reco_runs) or the start of
   max as_of_date (reco_predictions, which has no timestamp); as_of_date = the data date the table covers. Empty tables
   give row_count 0 and null latest_at / as_of_date (fresh warehouse). #}
select 'reco_eval' as source, cast(max(evaluated_at) as timestamp) as latest_at, count(*) as row_count, max(validation_end) as as_of_date
from {{ source('reco', 'reco_eval') }}
union all
select 'reco_predictions', cast(max(as_of_date) as timestamp), count(*), max(as_of_date)
from {{ source('reco', 'reco_predictions') }}
union all
select 'reco_runs', cast(max(created_at) as timestamp), count(*), max(as_of_date)
from {{ source('reco', 'reco_runs') }}
