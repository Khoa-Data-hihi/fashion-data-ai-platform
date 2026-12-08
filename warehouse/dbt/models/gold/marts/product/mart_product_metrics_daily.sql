{# Additive measures only, by day x index group x product type (modest grain). No '(All)' rows: totals are sums. #}
select
    l.date_day,
    coalesce(a.index_group_name, '(unknown)') as index_group,
    coalesce(a.product_type_name, '(unknown)') as product_type,
    sum(l.price) as sales,
    count(*) as units,
    count(*) as lines
from {{ ref('fact_sales_line') }} as l
left join {{ ref('dim_article') }} as a on l.article_id = a.article_id
group by l.date_day, coalesce(a.index_group_name, '(unknown)'), coalesce(a.product_type_name, '(unknown)')
