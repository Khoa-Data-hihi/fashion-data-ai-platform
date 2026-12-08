{{ config(tags=['product']) }}
{# The '(All)' row of every period equals a recompute from fact_sales_line + dim_article: articles_sold, new_articles (first sale in the
   period and not launch-censored, BR08), sales, units. #}
with expected as (
    select
        p.period_type, p.period_label,
        count(distinct l.article_id) as articles_sold,
        count(distinct l.article_id) filter (
            where a.first_sale_date between p.period_start and p.period_end and not a.is_launch_censored) as new_articles,
        sum(l.price) as sales,
        count(*) as units
    from {{ ref('mart_product_period') }} as p
    inner join {{ ref('fact_sales_line') }} as l on l.date_day between p.period_start and p.period_end
    left join {{ ref('dim_article') }} as a on l.article_id = a.article_id
    group by p.period_type, p.period_label
)

select m.period_type, m.period_label
from {{ ref('mart_product_metrics_period') }} as m
left join expected as e on e.period_type = m.period_type and e.period_label = m.period_label
where m.breakdown = '(All)'
  and (m.articles_sold <> coalesce(e.articles_sold, 0)
       or m.new_articles <> coalesce(e.new_articles, 0)
       or m.units <> coalesce(e.units, 0)
       or abs(m.sales - coalesce(e.sales, 0)) > 1e-6 * greatest(1, abs(m.sales)))
