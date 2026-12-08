{# One row per source table of the product domain (transactions, articles). Same columns and meaning as mart_sales_data_status. #}
{% set asof = "cast('" ~ var('as_of_date') ~ "' as date)" %}
select 'transactions' as source, max(t_dat) as latest_at, count(*) as row_count, {{ asof }} as as_of_date,
    'fact_sales_line' as gold_table, (select count(*) from {{ ref('fact_sales_line') }}) as gold_row_count
from {{ ref('transactions') }}
union all
select 'articles', {{ asof }}, count(*), {{ asof }}, 'dim_article', (select count(*) from {{ ref('dim_article') }})
from {{ ref('articles') }}
