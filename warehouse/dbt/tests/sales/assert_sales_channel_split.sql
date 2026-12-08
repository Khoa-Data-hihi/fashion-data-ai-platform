{{ config(tags=['sales']) }}
{# BR05: online_sales + store_sales + unknown-channel sales = sales on every row of the period mart; channel rows carry
   their whole sales in one side, and the '(unknown)' channel bucket carries none of it (sales_channel stays '(unknown)'
   for an unmapped id; silver's accepted_values test normally stops the build first). #}
select period_type, period_label, breakdown, sales_channel
from {{ ref('mart_sales_metrics_period') }}
where abs(online_sales + store_sales - sales) > 1e-6 * greatest(1, abs(sales))
   or (sales_channel = 'Online' and abs(store_sales) > 1e-9)
   or (sales_channel = 'Store' and abs(online_sales) > 1e-9)
   or (sales_channel = '(unknown)' and (abs(online_sales) > 1e-9 or abs(store_sales) > 1e-9))

union all

{# whole-warehouse check: online + store + unknown = sales, from the lines (the unknown part = lines with neither flag) #}
select 'ltd-lines', 'check', 'lines', 'mismatch'
from (
    select
        sum(price) as sales,
        sum(price) filter (where is_online) as online_sales,
        sum(price) filter (where is_store) as store_sales,
        coalesce(sum(price) filter (where not is_online and not is_store), 0.0) as unknown_sales,
        count_if(is_online and is_store) as both_flags
    from {{ ref('fact_sales_line') }}
)
where abs(coalesce(online_sales, 0) + coalesce(store_sales, 0) + unknown_sales - sales) > 1e-6 * greatest(1, abs(sales))
   or both_flags > 0
