{# Silver articles + first sale (BR08 launch date). Never-sold articles keep NULL first_sale_*. #}
with first_sale as (
    select article_id, min(date_day) as first_sale_date
    from {{ ref('fact_sales_line') }}
    group by article_id
)

select
    a.*,
    f.first_sale_date,
    {{ iso_week_start('f.first_sale_date') }} as first_sale_week,
    coalesce(
        f.first_sale_date < cast('{{ var("data_start_date") }}' as date) + {{ var("launch_warmup_weeks") * 7 }},
        false
    ) as is_launch_censored
from {{ ref('articles') }} as a
left join first_sale as f on a.article_id = f.article_id
