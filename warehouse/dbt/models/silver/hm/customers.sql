{# Silver customers: typed, 1:1 with the source. Age band per BR07 via the age_band macro. #}
select
    cast(customer_id as varchar) as customer_id,
    cast("FN" as double) as fn,
    cast("Active" as double) as active,
    ("FN" is not null) as fn_flag,
    ("Active" is not null) as active_flag,
    nullif(upper(trim(club_member_status)), '') as club_member_status,
    nullif(upper(trim(fashion_news_frequency)), '') as fashion_news_frequency,
    cast(age as integer) as age,
    {{ age_band('cast(age as integer)') }} as age_band,
    cast(postal_code as varchar) as postal_code
from {{ source('hm', 'customers') }}
