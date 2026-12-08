{{ config(tags=['sales']) }}
{# BR04: visit = customer x day x channel. Returns failing rows (0 = pass). #}
select 'duplicate visit_key' as problem, visit_key as detail
from {{ ref('fact_visit') }}
group by visit_key
having count(*) > 1

union all
select 'duplicate customer/day/channel', customer_id || '|' || cast(date_day as varchar) || '|' || coalesce(sales_channel, '')
from {{ ref('fact_visit') }}
group by customer_id, date_day, sales_channel
having count(*) > 1

union all
select 'visit lines do not add up to fact_sales_line rows', cast(v.n as varchar) || ' vs ' || cast(l.n as varchar)
from (select coalesce(sum(lines), 0) as n from {{ ref('fact_visit') }}) as v
cross join (select count(*) as n from {{ ref('fact_sales_line') }}) as l
where v.n <> l.n

union all
select 'visit sales do not add up to fact_sales_line sales', cast(v.s as varchar) || ' vs ' || cast(l.s as varchar)
from (select coalesce(sum(sales), 0) as s from {{ ref('fact_visit') }}) as v
cross join (select coalesce(sum(price), 0) as s from {{ ref('fact_sales_line') }}) as l
where abs(v.s - l.s) > 1e-6 * greatest(1, abs(l.s))
