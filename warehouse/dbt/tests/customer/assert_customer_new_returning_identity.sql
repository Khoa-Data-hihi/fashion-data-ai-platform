{{ config(tags=['customer']) }}
{# Identity on EVERY row: new_customers + new_customers_unreported + returning_customers = active_customers (every active customer's
   first purchase is before the period start, or inside the period and then reportable or not, BR03). From the first period that
   starts on/after new_customer_start_date nothing is unreported, so new + returning = active there. #}
select period_type, period_label, breakdown, 'identity broken' as problem
from {{ ref('mart_customer_metrics_period') }}
where new_customers + new_customers_unreported + returning_customers <> active_customers
union all
select period_type, period_label, breakdown, 'unreported customers after the reporting start'
from {{ ref('mart_customer_metrics_period') }}
where period_start >= cast('{{ var("new_customer_start_date") }}' as date) and new_customers_unreported <> 0
union all
select period_type, period_label, breakdown, 'new customers before the reporting start'
from {{ ref('mart_customer_metrics_period') }}
where period_end < cast('{{ var("new_customer_start_date") }}' as date) and new_customers <> 0
