{{ config(tags=['sales']) }}
{# BR07: exactly one band per customer, null age -> Unknown, bands consistent with var age_bands. #}
{% set bands = var('age_bands') %}
select 'customer_id not unique in dim_customer' as problem, customer_id as detail
from {{ ref('dim_customer') }}
group by customer_id
having count(*) > 1

union all
select 'band missing or not in var age_bands', customer_id
from {{ ref('dim_customer') }}
where age_band is null
   or age_band not in ({% for b in bands %}'{{ b.label }}'{{ ',' if not loop.last }}{% endfor %})

union all
select 'null age is not Unknown', customer_id
from {{ ref('dim_customer') }}
where age is null and age_band <> 'Unknown'

union all
select 'age outside its band', customer_id
from {{ ref('dim_customer') }}
where age is not null and (
    age_band = 'Unknown'
    {%- for b in bands if b.min is not none %}
    or (age_band = '{{ b.label }}' and age not between {{ b.min }} and {{ b.max }})
    {%- endfor %}
)
