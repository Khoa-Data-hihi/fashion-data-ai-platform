{# Silver customers + purchase history. Flags, not filters: customers without purchases stay (NULL dates, 0 lines). #}
with purchases as (
    select
        customer_id,
        min(date_day) as first_purchase_date,
        max(date_day) as last_purchase_date,
        count(*) as purchase_line_count
    from {{ ref('fact_sales_line') }}
    group by customer_id
)

select
    c.*,
    p.first_purchase_date,
    p.last_purchase_date,
    coalesce(p.purchase_line_count, 0) as purchase_line_count,
    coalesce(p.first_purchase_date >= cast('{{ var("new_customer_start_date") }}' as date), false) as is_new_customer_reportable,
    cast(date_trunc('month', p.first_purchase_date) as date) as cohort_month
from {{ ref('customers') }} as c
left join purchases as p on c.customer_id = p.customer_id
