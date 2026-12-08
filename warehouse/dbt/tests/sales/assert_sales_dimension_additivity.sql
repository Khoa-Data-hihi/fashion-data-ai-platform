{{ config(tags=['sales']) }}
{# For each dimension and period: sum of the value rows' sales/units = the '(All)' row (additive measures). visits too for sales_channel (a visit has one channel). #}
{% for d in sales_dimensions() %}
select '{{ d }}' as breakdown, t.period_type, t.period_label
from {{ ref('mart_sales_metrics_period') }} as t
inner join (
    select period_type, period_label, sum(sales) as sales, sum(units) as units, sum(visits) as visits, count(*) as n
    from {{ ref('mart_sales_metrics_period') }}
    where breakdown = '{{ d }}'
    group by period_type, period_label
) as s using (period_type, period_label)
where t.breakdown = '(All)'
  and (abs(t.sales - s.sales) > 1e-6 * greatest(1, abs(t.sales)) or t.units <> s.units
       {% if d == 'sales_channel' %}or t.visits <> s.visits{% endif %})
union all
select '{{ d }}' || ' (no rows)', t.period_type, t.period_label
from {{ ref('mart_sales_metrics_period') }} as t
where t.breakdown = '(All)'
  and not exists (select 1 from {{ ref('mart_sales_metrics_period') }} as s
                  where s.breakdown = '{{ d }}' and s.period_type = t.period_type and s.period_label = t.period_label)
{{ 'union all' if not loop.last }}
{% endfor %}
