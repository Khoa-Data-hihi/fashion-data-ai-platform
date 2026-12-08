{{ config(tags=['customer']) }}
{# Each customer has ONE value per dimension, so EVERY customer measure (also the distinct counts) ties EXACTLY: sum over the values
   of one dimension = the '(All)' row, in every period. This is the customer-domain counterpart of the sales additivity test;
   the non-additivity here is across periods (see assert_customer_active_customers_non_additive). #}
{% set measures = ['active_customers', 'new_customers', 'new_customers_unreported', 'returning_customers', 'repeat_customers',
                   'active_customers_90d', 'lapsed_customers', 'omnichannel_customers', 'store_only_customers',
                   'online_only_customers', 'visits'] %}
{% for d in customer_dimensions() %}
select '{{ d }}' as breakdown, t.period_type, t.period_label
from {{ ref('mart_customer_metrics_period') }} as t
left join (
    select period_type, period_label,
        {%- for m in measures %}
        sum({{ m }}) as {{ m }},
        {%- endfor %}
        sum(sales) as sales
    from {{ ref('mart_customer_metrics_period') }}
    where breakdown = '{{ d }}'
    group by period_type, period_label
) as s on s.period_type = t.period_type and s.period_label = t.period_label
where t.breakdown = '(All)'
  and (abs(t.sales - coalesce(s.sales, 0)) > 1e-6 * greatest(1, abs(t.sales))
       {%- for m in measures %}
       or t.{{ m }} <> coalesce(s.{{ m }}, 0)
       {%- endfor %})
{{ 'union all' if not loop.last }}
{% endfor %}
