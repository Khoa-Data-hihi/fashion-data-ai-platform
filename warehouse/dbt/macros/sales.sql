{#
  The eight sales dimensions as (output column, source column in int_sales__lines). Shared by the marts and the
  reconciliation tests so the list lives in one place. docs/design.md section 6 lists the same dimensions.
#}
{% macro sales_dimensions() -%}
    {{ return(['index_group', 'product_group', 'garment_group', 'department', 'colour_group', 'sales_channel', 'age_band', 'club_member_status']) }}
{%- endmacro %}
