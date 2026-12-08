{# Silver transactions: 1:1 with the source (one row per unit sold). NO dedup, NO filter, no synthetic row id. #}
select
    cast(t.t_dat as date) as t_dat,
    cast(t.customer_id as varchar) as customer_id,
    cast(t.article_id as varchar) as article_id,
    cast(t.price as double) as price,
    cast(t.sales_channel_id as integer) as sales_channel_id,
    ch.sales_channel as sales_channel
from {{ source('hm', 'transactions') }} as t
left join {{ ref('ref_sales_channel') }} as ch
    on cast(t.sales_channel_id as integer) = ch.sales_channel_id
