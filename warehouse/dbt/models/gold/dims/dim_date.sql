{# Date spine DATA_START..as_of_date (frozen clock, no current_date). ISO weeks (BR06). #}
with spine as (
    select cast(d as date) as date_day
    from generate_series(
        cast('{{ var("data_start_date") }}' as date),
        cast('{{ var("as_of_date") }}' as date),
        interval 1 day
    ) as t(d)
)

select
    date_day,
    cast(isoyear(date_day) as integer) as iso_year,
    cast(weekofyear(date_day) as integer) as iso_week,
    cast(isoyear(date_day) as varchar) || '-W' || lpad(cast(weekofyear(date_day) as varchar), 2, '0') as iso_week_label,
    {{ iso_week_start('date_day') }} as week_start,
    {{ iso_week_start('date_day') }} + 6 as week_end,
    cast(date_trunc('month', date_day) as date) as month_start,
    strftime(date_day, '%Y-%m') as month_label,
    ({{ iso_week_start('date_day') }} + 6) <= cast('{{ var("as_of_date") }}' as date) as is_week_complete,
    cast(date_trunc('month', date_day) + interval 1 month - interval 1 day as date)
        <= cast('{{ var("as_of_date") }}' as date) as is_month_complete
from spine
