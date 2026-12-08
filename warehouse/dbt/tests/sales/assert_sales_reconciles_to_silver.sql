{{ config(tags=['sales']) }}
{# fact_sales_line row count and SUM(price) equal silver.transactions; gold dims keep every silver row; data_status counts match. #}
select 'fact_sales_line rows or price differ from silver' as problem,
    cast(f.n as varchar) || ' / ' || cast(f.p as varchar) || ' vs ' || cast(s.n as varchar) || ' / ' || cast(s.p as varchar) as detail
from (select count(*) as n, sum(price) as p from {{ ref('fact_sales_line') }}) as f
cross join (select count(*) as n, sum(price) as p from {{ ref('transactions') }}) as s
where f.n <> s.n or abs(f.p - s.p) > 1e-6 * greatest(1, abs(s.p))

union all
select 'dim_customer rows differ from silver.customers', cast(a.n as varchar) || ' vs ' || cast(b.n as varchar)
from (select count(*) as n from {{ ref('dim_customer') }}) as a cross join (select count(*) as n from {{ ref('customers') }}) as b
where a.n <> b.n

union all
select 'dim_article rows differ from silver.articles', cast(a.n as varchar) || ' vs ' || cast(b.n as varchar)
from (select count(*) as n from {{ ref('dim_article') }}) as a cross join (select count(*) as n from {{ ref('articles') }}) as b
where a.n <> b.n

union all
select 'data_status row_count differs from silver', source
from {{ ref('mart_sales_data_status') }} as d
where d.row_count <> case d.source
        when 'transactions' then (select count(*) from {{ ref('transactions') }})
        when 'customers' then (select count(*) from {{ ref('customers') }})
        when 'articles' then (select count(*) from {{ ref('articles') }}) end
   or d.gold_row_count <> d.row_count
   or d.latest_at <> cast('{{ var("as_of_date") }}' as date)

union all
select 'daily mart sales or units differ from fact_sales_line', cast(d.n as varchar) || ' vs ' || cast(f.n as varchar)
from (select coalesce(sum(units), 0) as n, coalesce(sum(sales), 0) as s, coalesce(sum(lines), 0) as l from {{ ref('mart_sales_metrics_daily') }}) as d
cross join (select count(*) as n, sum(price) as s from {{ ref('fact_sales_line') }}) as f
where d.n <> f.n or d.l <> f.n or abs(d.s - f.s) > 1e-6 * greatest(1, abs(f.s))
