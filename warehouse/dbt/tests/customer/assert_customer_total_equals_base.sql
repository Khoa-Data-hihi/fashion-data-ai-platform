{{ config(tags=['customer']) }}
{# The '(All)' row of every period equals a recompute from fact_visit + dim_customer (independent of the int_ helpers) for
   active, new, new_unreported, returning, channel mix, visits and sales. #}
with per_customer as (
    select
        p.period_type, p.period_label, p.period_start, p.period_end, v.customer_id,
        count(*) as n_visits, count_if(v.sales_channel = 'Store') as store_v, count_if(v.sales_channel = 'Online') as online_v,
        sum(v.sales) as sales
    from {{ ref('mart_customer_period') }} as p
    inner join {{ ref('fact_visit') }} as v on v.date_day between p.period_start and p.period_end
    group by p.period_type, p.period_label, p.period_start, p.period_end, v.customer_id
),

expected as (
    select
        pc.period_type, pc.period_label,
        count(*) as active_customers,
        count_if(c.first_purchase_date between pc.period_start and pc.period_end and c.is_new_customer_reportable) as new_customers,
        count_if(c.first_purchase_date between pc.period_start and pc.period_end and not c.is_new_customer_reportable) as new_customers_unreported,
        count_if(c.first_purchase_date < pc.period_start) as returning_customers,
        count_if(pc.store_v > 0 and pc.online_v > 0) as omnichannel_customers,
        count_if(pc.store_v > 0 and pc.online_v = 0) as store_only_customers,
        count_if(pc.online_v > 0 and pc.store_v = 0) as online_only_customers,
        sum(pc.n_visits) as visits,
        sum(pc.sales) as sales
    from per_customer as pc
    inner join {{ ref('dim_customer') }} as c on pc.customer_id = c.customer_id
    group by pc.period_type, pc.period_label
)

select m.period_type, m.period_label
from {{ ref('mart_customer_metrics_period') }} as m
left join expected as e on e.period_type = m.period_type and e.period_label = m.period_label
where m.breakdown = '(All)'
  and (m.active_customers <> coalesce(e.active_customers, 0)
       or m.new_customers <> coalesce(e.new_customers, 0)
       or m.new_customers_unreported <> coalesce(e.new_customers_unreported, 0)
       or m.returning_customers <> coalesce(e.returning_customers, 0)
       or m.omnichannel_customers <> coalesce(e.omnichannel_customers, 0)
       or m.store_only_customers <> coalesce(e.store_only_customers, 0)
       or m.online_only_customers <> coalesce(e.online_only_customers, 0)
       or m.visits <> coalesce(e.visits, 0)
       or abs(m.sales - coalesce(e.sales, 0)) > 1e-6 * greatest(1, abs(m.sales)))
