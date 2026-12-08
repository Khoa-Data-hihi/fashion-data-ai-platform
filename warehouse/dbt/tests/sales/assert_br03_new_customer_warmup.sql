{{ config(tags=['sales']) }}
{# BR03: is_new_customer_reportable only for first purchases on/after var new_customer_start_date (reported from 2019-03-01,
   a warm-up of about 5.5-6 months after the data start, month granularity). #}
select customer_id
from {{ ref('dim_customer') }}
where (is_new_customer_reportable
       and (first_purchase_date is null or first_purchase_date < cast('{{ var("new_customer_start_date") }}' as date)))
   or (not is_new_customer_reportable and first_purchase_date >= cast('{{ var("new_customer_start_date") }}' as date))
