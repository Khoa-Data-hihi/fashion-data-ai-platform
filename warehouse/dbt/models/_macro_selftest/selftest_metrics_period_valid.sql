{{ config(enabled=var('macro_selftest', false), schema='selftest', tags=['macro_selftest']) }}
select 'week' as period_type, 'ok' as period_label, '(All)' as dimension_value, 10 as v
union all select 'week', 'ok', 'Store', 4
union all select 'week', 'ok', 'Online', 5
union all select 'month', 'ok2', '(All)', 7
