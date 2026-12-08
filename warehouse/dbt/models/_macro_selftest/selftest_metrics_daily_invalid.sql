{{ config(enabled=var('macro_selftest', false), schema='selftest', tags=['macro_selftest']) }}
select date '2020-09-21' as d, 'Store' as dimension_value, 1 as v
union all select date '2020-09-21', '(All)', 1
