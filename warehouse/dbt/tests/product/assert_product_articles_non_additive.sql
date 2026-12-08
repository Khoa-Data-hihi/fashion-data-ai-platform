{{ config(tags=['product']) }}
{# articles_sold is NOT additive across periods (LTD < sum of weeks and of months, strictly); new_articles is (an article is new once:
   sum over weeks = sum over months = LTD). articles_sold never exceeds the articles of dim_article. #}
with t as (
    select period_type, sum(articles_sold) as sold, sum(new_articles) as new
    from {{ ref('mart_product_metrics_period') }}
    where breakdown = '(All)'
    group by period_type
)

select 'articles_sold: LTD is not smaller than sum of ' || o.period_type as problem
from t as l inner join t as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd' and l.sold >= o.sold
union all
select 'new_articles not additive across ' || o.period_type
from t as l inner join t as o on o.period_type in ('week', 'month')
where l.period_type = 'ltd' and l.new <> o.new
union all
select 'articles_sold exceeds dim_article on ' || breakdown || ' ' || period_label
from {{ ref('mart_product_metrics_period') }}
where articles_sold > (select count(*) from {{ ref('dim_article') }})
