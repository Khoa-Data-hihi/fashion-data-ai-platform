{{ config(tags=['sales']) }}
{# BR03: new_customer_start_date must lie in [data_start_date + (warmup_months - 1) months,
   data_start_date + warmup_months months + 1 month], so editing one var without the other fails.
   Defaults: [2019-02-20, 2019-04-20]; the approved start 2019-03-01 (month granularity) is inside. Returns a row on failure. #}
with v as (
    select
        cast('{{ var("data_start_date") }}' as date) as data_start,
        cast('{{ var("new_customer_start_date") }}' as date) as start_date,
        {{ var("warmup_months") }} as warmup_months
)
select start_date, data_start, warmup_months,
    cast(data_start + to_months(cast(warmup_months - 1 as integer)) as date) as lower_bound,
    cast(data_start + to_months(cast(warmup_months + 1 as integer)) as date) as upper_bound
from v
where start_date < cast(data_start + to_months(cast(warmup_months - 1 as integer)) as date)
   or start_date > cast(data_start + to_months(cast(warmup_months + 1 as integer)) as date)
