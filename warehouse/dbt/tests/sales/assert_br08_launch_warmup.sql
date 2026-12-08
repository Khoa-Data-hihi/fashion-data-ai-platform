{{ config(tags=['sales']) }}
{# BR08: launch-censored = first sale within var launch_warmup_weeks weeks of the data start; never-sold articles have NULL first sale. #}
select article_id
from {{ ref('dim_article') }}
where (first_sale_date is null and (is_launch_censored or first_sale_week is not null))
   or (first_sale_date is not null and is_launch_censored
       and first_sale_date >= cast('{{ var("data_start_date") }}' as date) + {{ var("launch_warmup_weeks") * 7 }})
   or (first_sale_date is not null and not is_launch_censored
       and first_sale_date < cast('{{ var("data_start_date") }}' as date) + {{ var("launch_warmup_weeks") * 7 }})
