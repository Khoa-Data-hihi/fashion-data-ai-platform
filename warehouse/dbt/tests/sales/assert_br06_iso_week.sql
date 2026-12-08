{{ config(tags=['sales']) }}
{# BR06: weeks are ISO weeks starting Monday; label must match an independent strftime computation. #}
select 'dim_date week_start is not a Monday' as problem, cast(date_day as varchar) as detail
from {{ ref('dim_date') }}
where isodow(week_start) <> 1
   or week_start > date_day or date_day > week_end or week_end - week_start <> 6

union all
select 'dim_date iso_week_label does not match the date', cast(date_day as varchar)
from {{ ref('dim_date') }}
where iso_week_label <> strftime(date_day, '%G-W%V')
   or month_label <> strftime(date_day, '%Y-%m')

union all
select 'fact_sales_line iso_week_start is not the Monday of the purchase week', cast(date_day as varchar)
from {{ ref('fact_sales_line') }}
where isodow(iso_week_start) <> 1 or iso_week_start > date_day or date_day - iso_week_start > 6
group by date_day

union all
select 'weekly period starts are not Mondays', period_label
from {{ ref('mart_sales_period') }}
where period_type = 'week' and isodow(period_start) <> 1
