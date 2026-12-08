{# Throwaway fixtures for the mart_contract macros. Disabled unless --vars '{macro_selftest: true}'.
   Run: uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --vars '{macro_selftest: true}' -s tag:macro_selftest
   Expected: tests named *_valid PASS; tests named *_invalid FAIL (3 failures, 5+ passes); see _selftest.yml. #}
{{ config(enabled=var('macro_selftest', false), schema='selftest', tags=['macro_selftest']) }}
{# case 'ok': total row exactly once. 'missing': no total. 'dup': two totals. #}
select 'week' as period_type, 'ok' as period_label, '(All)' as dimension_value, 10 as v
union all select 'week', 'ok', 'Store', 4
union all select 'week', 'ok', 'Online', 5
union all select 'month', 'missing', 'Store', 1
union all select 'month', 'missing', 'Online', 2
union all select 'ltd', 'dup', '(All)', 3
union all select 'ltd', 'dup', '(All)', 3
