{# One row per source table. latest_at = true freshness: max(t_dat) of transactions (customers and articles have no date,
   so they carry the as-of date). as_of_date = the frozen clock (var as_of_date); latest_at <= as_of_date. #}
{% set asof = "cast('" ~ var('as_of_date') ~ "' as date)" %}
select 'transactions' as source, max(t_dat) as latest_at, count(*) as row_count, {{ asof }} as as_of_date,
    'fact_sales_line' as gold_table, (select count(*) from {{ ref('fact_sales_line') }}) as gold_row_count
from {{ ref('transactions') }}
union all
select 'customers', {{ asof }}, count(*), {{ asof }}, 'dim_customer', (select count(*) from {{ ref('dim_customer') }})
from {{ ref('customers') }}
union all
select 'articles', {{ asof }}, count(*), {{ asof }}, 'dim_article', (select count(*) from {{ ref('dim_article') }})
from {{ ref('articles') }}
