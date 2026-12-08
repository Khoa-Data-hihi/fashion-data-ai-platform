{#
  One row per period x grid row. Grid = ONE total row ('(All)') plus, for each of the five product dimensions, one row per
  value with the other dimensions '(All)'. Every row is computed from the article x period base (int_product__article_period).
  Each article has ONE value per dimension, so articles_sold, new_articles, sales and units add up across the values of one
  dimension; they do not add up across periods (distinct articles). top1pct_* are rank-based and never additive.

  top1pct (documented in warehouse/dbt/README.md): inside each period x grid row the articles are ranked by sales, descending, ties broken
  by article_id ascending (deterministic); top1pct_articles = max(1, ceil(top_articles_share * articles_sold)) articles
  (exactly that many, ties at the boundary are NOT all included); top1pct_sales = their sales.
  new_articles = articles whose first sale date lies in the period AND that are not launch-censored (BR08).
#}
{% set dims = product_dimensions() %}
{% set grids = [none] + dims %}
{% set share = var('top_articles_share') %}
with ap as (
    select
        ap.*, p.period_end
    from {{ ref('int_product__article_period') }} as ap
    inner join {{ ref('mart_product_period') }} as p on ap.period_type = p.period_type and ap.period_start = p.period_start
),

agg as (
{%- for grid in grids %}
    select
        period_type, period_start, '{{ grid if grid else "(All)" }}' as breakdown,
        {%- for d in dims %}
        {% if d == grid %}{{ d }}{% else %}'(All)'{% endif %} as {{ d }},
        {%- endfor %}
        count(*) as articles_sold,
        count_if(first_sale_date >= period_start and first_sale_date <= period_end and not is_launch_censored) as new_articles,
        sum(sales) as sales,
        cast(sum(units) as bigint) as units,
        sum(sales) filter (where rn <= greatest(1, ceil({{ share }} * n))) as top1pct_sales,
        count_if(rn <= greatest(1, ceil({{ share }} * n))) as top1pct_articles
    from (
        select *,
            row_number() over (partition by period_type, period_start{% if grid %}, {{ grid }}{% endif %} order by sales desc, article_id) as rn,
            count(*) over (partition by period_type, period_start{% if grid %}, {{ grid }}{% endif %}) as n
        from ap
    )
    group by period_type, period_start{% if grid %}, {{ grid }}{% endif %}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
)

select
    p.period_type,
    p.period_label,
    p.period_sort,
    p.period_start,
    p.period_end,
    p.is_partial,
    p.data_through,
    a.breakdown,
    {%- for d in dims %}
    a.{{ d }},
    {%- endfor %}
    cast(a.articles_sold as bigint) as articles_sold,
    cast(a.new_articles as bigint) as new_articles,
    a.sales,
    a.units,
    a.top1pct_sales,
    cast(a.top1pct_articles as bigint) as top1pct_articles
from agg as a
inner join {{ ref('mart_product_period') }} as p
    on a.period_type = p.period_type and a.period_start = p.period_start
where a.breakdown <> '(All)'

union all

{# Total row for EVERY period of the catalogue, also periods without sales (measures 0). #}
select
    p.period_type,
    p.period_label,
    p.period_sort,
    p.period_start,
    p.period_end,
    p.is_partial,
    p.data_through,
    '(All)' as breakdown,
    {%- for d in dims %}
    '(All)' as {{ d }},
    {%- endfor %}
    cast(coalesce(a.articles_sold, 0) as bigint) as articles_sold,
    cast(coalesce(a.new_articles, 0) as bigint) as new_articles,
    coalesce(a.sales, 0.0) as sales,
    coalesce(a.units, 0) as units,
    coalesce(a.top1pct_sales, 0.0) as top1pct_sales,
    cast(coalesce(a.top1pct_articles, 0) as bigint) as top1pct_articles
from {{ ref('mart_product_period') }} as p
left join agg as a
    on a.period_type = p.period_type and a.period_start = p.period_start and a.breakdown = '(All)'
