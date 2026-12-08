{{ config(tags=['product']) }}
{# mart_product_lifecycle excludes launch-censored articles (BR08) and ties to the facts: launch weeks start on/after the week of the
   first non-censored date; cohort articles = non-censored sold articles; total sales/units = sales/units of those articles; every
   launched article sells in its launch week. #}
with launched as (
    select count(*) as n from {{ ref('dim_article') }} where first_sale_date is not null and not is_launch_censored
),

cohort_sizes as (
    select sum(cohort_articles) as n from (
        select distinct first_sale_week, index_group, cohort_articles from {{ ref('mart_product_lifecycle') }}
    )
),

kept as (
    select sum(l.price) as sales, count(*) as units
    from {{ ref('fact_sales_line') }} as l
    inner join {{ ref('dim_article') }} as a on l.article_id = a.article_id
    where not a.is_launch_censored
),

lifecycle as (
    select sum(sales) as sales, sum(units) as units from {{ ref('mart_product_lifecycle') }}
)

select 'launch week of a censored article' as problem, cast(first_sale_week as varchar) as detail
from {{ ref('mart_product_lifecycle') }}
where first_sale_week < {{ iso_week_start("cast('" ~ var('data_start_date') ~ "' as date) + " ~ (var('launch_warmup_weeks') * 7)) }}
union all
select 'cohort articles differ from non-censored sold articles', cast(c.n as varchar)
from cohort_sizes as c, launched as l where c.n <> l.n
union all
select 'sales or units differ from the non-censored lines', cast(l.sales as varchar)
from lifecycle as l, kept as k
where abs(l.sales - k.sales) > 1e-6 * greatest(1, abs(k.sales)) or l.units <> k.units
union all
select 'launch week without sales of its own articles', cast(first_sale_week as varchar)
from {{ ref('mart_product_lifecycle') }}
where weeks_since_launch = 0 and articles_active <> cohort_articles
union all
select 'more active articles than cohort articles', cast(first_sale_week as varchar)
from {{ ref('mart_product_lifecycle') }}
where articles_active > cohort_articles
