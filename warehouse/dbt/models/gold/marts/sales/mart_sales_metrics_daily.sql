{# Additive measures only, by day and dimension values. No '(All)' rows: totals are sums. #}
select
    date_day,
    sales_channel,
    index_group,
    garment_group,
    age_band,
    club_member_status,
    sum(price) as sales,
    count(*) as units,
    count(*) as lines
from {{ ref('int_sales__lines') }}
group by date_day, sales_channel, index_group, garment_group, age_band, club_member_status
