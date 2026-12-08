{{ config(tags=['product']) }}
{# Each article has ONE value per dimension, so articles_sold, new_articles, sales and units tie EXACTLY across the values of one
   dimension in every period. (top1pct_* are rank-based and deliberately not additive.) #}
{% for d in product_dimensions() %}
select '{{ d }}' as breakdown, t.period_type, t.period_label
from {{ ref('mart_product_metrics_period') }} as t
left join (
    select period_type, period_label, sum(articles_sold) as articles_sold, sum(new_articles) as new_articles,
        sum(sales) as sales, sum(units) as units
    from {{ ref('mart_product_metrics_period') }}
    where breakdown = '{{ d }}'
    group by period_type, period_label
) as s on s.period_type = t.period_type and s.period_label = t.period_label
where t.breakdown = '(All)'
  and (t.articles_sold <> coalesce(s.articles_sold, 0) or t.new_articles <> coalesce(s.new_articles, 0)
       or t.units <> coalesce(s.units, 0) or abs(t.sales - coalesce(s.sales, 0)) > 1e-6 * greatest(1, abs(t.sales)))
{{ 'union all' if not loop.last }}
{% endfor %}
