{# ISO week start (Monday), BR06. DuckDB date_trunc('week') is Monday-based. Returns a DATE. #}
{% macro iso_week_start(date_expr) -%}
    cast(date_trunc('week', cast({{ date_expr }} as date)) as date)
{%- endmacro %}

{# Age band label (BR07) from var('age_bands'): a CASE over min/max (inclusive); null age -> the band with null bounds. #}
{% macro age_band(age_expr) -%}
    case
    {%- for b in var('age_bands') if b.min is not none %}
        when {{ age_expr }} between {{ b.min }} and {{ b.max }} then '{{ b.label }}'
    {%- endfor %}
        else {% for b in var('age_bands') if b.min is none %}'{{ b.label }}'{% else %}'Unknown'{% endfor %}
    end
{%- endmacro %}
