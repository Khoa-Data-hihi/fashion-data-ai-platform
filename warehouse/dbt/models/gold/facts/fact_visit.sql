{# Visit (BR04) = one customer on one day in one channel. Built once from the lines and reused by the marts. #}
select
    visit_key,
    customer_id,
    date_day,
    sales_channel,
    count(*) as lines,
    sum(price) as sales,
    count(distinct article_id) as article_count
from {{ ref('fact_sales_line') }}
group by visit_key, customer_id, date_day, sales_channel
