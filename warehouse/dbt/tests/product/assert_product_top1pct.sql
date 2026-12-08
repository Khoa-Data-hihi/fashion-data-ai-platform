{{ config(tags=['product']) }}
{# top1pct (rank by sales desc, ties by article_id asc; max(1, ceil(top_articles_share * articles_sold)) articles):
   bounds on every row, and a recompute of the LTD '(All)' row from fact_sales_line. Concentration >= article share (top articles
   hold at least their proportional share of sales). #}
select period_type, period_label, breakdown, 'bounds' as problem
from {{ ref('mart_product_metrics_period') }}
where top1pct_sales > sales + 1e-6
   or top1pct_articles > articles_sold
   or (articles_sold > 0 and top1pct_articles <> greatest(1, ceil({{ var('top_articles_share') }} * articles_sold)))
   or (articles_sold = 0 and (top1pct_articles <> 0 or top1pct_sales <> 0))
   or (articles_sold > 0 and top1pct_sales * articles_sold < sales * top1pct_articles - 1e-6)

union all
select m.period_type, m.period_label, m.breakdown, 'LTD recompute differs'
from {{ ref('mart_product_metrics_period') }} as m
where m.period_type = 'ltd' and m.breakdown = '(All)'
  and abs(m.top1pct_sales - (
      select coalesce(sum(sales), 0) from (
          select sum(price) as sales,
              row_number() over (order by sum(price) desc, article_id) as rn,
              count(*) over () as n
          from {{ ref('fact_sales_line') }}
          group by article_id
      ) where rn <= greatest(1, ceil({{ var('top_articles_share') }} * n)))) > 1e-6 * greatest(1, m.sales)
