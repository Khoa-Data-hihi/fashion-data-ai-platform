{#
  Mart contract tests (docs/design.md 7.4). Each test returns the rows that break the rule (0 rows = pass).

  mart_has_total_row(model, column_name, total_value='(All)')
    Applied on mart_<d>_metrics_period. `column_name` is the dimension column that carries the total
    marker (e.g. dimension_value). Rule: for every (period_type, period_label) present in the model,
    and for every combination of the other "scope" columns, there is EXACTLY ONE row with
    column_name = total_value.
    "Other scope columns" are given by the optional `partition_by` list (default: none); the period
    key is always [period_type, period_label]. If a mart has several dimension columns, pass the
    other dimension columns in partition_by, e.g. partition_by=['dimension_name'].
    Fails for: a period/partition with no total row, or with more than one.

  mart_no_total_rows(model, column_name, total_value='(All)')
    Applied on mart_<d>_metrics_daily (additive only). Fails for every row where column_name = total_value.
#}
{% test mart_has_total_row(model, column_name, total_value='(All)', partition_by=[]) %}
{%- set keys = ['period_type', 'period_label'] + partition_by -%}
select {{ keys | join(', ') }}, count_if({{ column_name }} = '{{ total_value }}') as n_total_rows
from {{ model }}
group by {{ keys | join(', ') }}
having count_if({{ column_name }} = '{{ total_value }}') <> 1
{% endtest %}

{% test mart_no_total_rows(model, column_name, total_value='(All)') %}
select *
from {{ model }}
where {{ column_name }} = '{{ total_value }}'
{% endtest %}
