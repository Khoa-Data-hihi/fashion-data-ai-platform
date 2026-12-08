{#
  EXTRA table (not part of the four-mart contract): launch cohorts. An article's launch week = ISO week of its first sale
  (dim_article.first_sale_week). Launch-censored articles (BR08: first sale within launch_warmup_weeks of the data start)
  are EXCLUDED. One row per launch week x index_group x weeks_since_launch (0 = launch week ... up to the as-of week),
  zero-activity weeks included. An article has one index group, so sales/units/articles_active add up across index groups
  and across launch weeks; cohort_articles repeats on every row of a cohort (never sum it over weeks_since_launch).
#}
{% set asof = "cast('" ~ var('as_of_date') ~ "' as date)" %}
with launched as (
    select article_id, first_sale_week, coalesce(index_group_name, '(unknown)') as index_group
    from {{ ref('dim_article') }}
    where first_sale_date is not null and not is_launch_censored
),

cohorts as (
    select first_sale_week, index_group, count(*) as cohort_articles
    from launched
    group by first_sale_week, index_group
),

weeks_since as (
    select unnest(generate_series(0, cast(datediff('day', cast('{{ var("data_start_date") }}' as date), {{ asof }}) / 7 + 1 as integer))) as k
),

activity as (
    select
        n.first_sale_week,
        n.index_group,
        cast(datediff('day', n.first_sale_week, {{ iso_week_start('l.date_day') }}) / 7 as integer) as weeks_since_launch,
        count(distinct l.article_id) as articles_active,
        sum(l.price) as sales,
        count(*) as units
    from {{ ref('fact_sales_line') }} as l
    inner join launched as n on l.article_id = n.article_id
    group by n.first_sale_week, n.index_group, cast(datediff('day', n.first_sale_week, {{ iso_week_start('l.date_day') }}) / 7 as integer)
)

select
    c.first_sale_week,
    c.index_group,
    cast(w.k as integer) as weeks_since_launch,
    c.cohort_articles,
    cast(coalesce(a.articles_active, 0) as bigint) as articles_active,
    coalesce(a.sales, 0.0) as sales,
    cast(coalesce(a.units, 0) as bigint) as units,
    (c.first_sale_week + to_days(cast(w.k * 7 + 6 as integer))) > {{ asof }} as is_partial
from cohorts as c
inner join weeks_since as w on c.first_sale_week + to_days(cast(w.k * 7 as integer)) <= {{ asof }}
left join activity as a
    on a.first_sale_week = c.first_sale_week and a.index_group = c.index_group and a.weeks_since_launch = w.k
