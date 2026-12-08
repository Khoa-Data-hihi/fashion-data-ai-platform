{#
  Additive measures only, by day and the four customer dimensions (each customer has ONE value per dimension, so every
  measure here adds up across dimension values). No '(All)' rows: totals are sums. sales_channel is NOT a grain here:
  a customer can buy in both channels on the first day, so new_customers would not add up across channels.
  new_customers = reportable first purchases (BR03) on that day; 0 before the reporting start.
#}
with per_customer_day as (
    select
        customer_hash,
        date_day,
        count(*) as visits,
        sum(sales) as sales,
        sum(units) as units
    from {{ ref('int_customer__visits') }}
    group by customer_hash, date_day
)

select
    d.date_day,
    {%- for dim in customer_dimensions() %}
    p.{{ dim }},
    {%- endfor %}
    cast(count_if(d.date_day = p.first_purchase_date and p.is_new_customer_reportable) as bigint) as new_customers,
    cast(sum(d.visits) as bigint) as visits,
    sum(d.sales) as sales,
    cast(sum(d.units) as bigint) as units
from per_customer_day as d
inner join {{ ref('int_customer__profile') }} as p on d.customer_hash = p.customer_hash
group by d.date_day{% for dim in customer_dimensions() %}, p.{{ dim }}{% endfor %}
