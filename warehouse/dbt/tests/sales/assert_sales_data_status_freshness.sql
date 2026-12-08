{{ config(tags=['sales']) }}
{# latest_at (true freshness) never lies after as_of_date (the frozen clock); for transactions it equals max(t_dat). #}
select source, latest_at, as_of_date
from {{ ref('mart_sales_data_status') }}
where latest_at > as_of_date
   or (source = 'transactions' and latest_at <> (select max(t_dat) from {{ ref('transactions') }}))
