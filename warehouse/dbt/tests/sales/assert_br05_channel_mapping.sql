{{ config(tags=['sales']) }}
{# BR05: the seed ref_sales_channel equals var sales_channel_map. #}
with expected as (
    {% for code, name in var('sales_channel_map').items() -%}
    select cast({{ code }} as integer) as sales_channel_id, '{{ name }}' as sales_channel
    {{ 'union all' if not loop.last }}
    {% endfor %}
),

actual as (
    select sales_channel_id, sales_channel from {{ ref('ref_sales_channel') }}
)

select 'in var but not in seed' as problem, sales_channel_id, sales_channel
from (select * from expected except select * from actual)
union all
select 'in seed but not in var', sales_channel_id, sales_channel
from (select * from actual except select * from expected)
