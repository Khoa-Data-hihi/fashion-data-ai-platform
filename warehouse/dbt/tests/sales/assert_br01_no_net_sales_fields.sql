{{ config(tags=['sales']) }}
{# BR01: sales is gross; no discount / net / refund column may exist in silver.transactions or fact_sales_line. #}
select table_name, column_name
from information_schema.columns
where (
        (table_schema = '{{ ref("transactions").schema }}' and table_name = '{{ ref("transactions").identifier }}')
     or (table_schema = '{{ ref("fact_sales_line").schema }}' and table_name = '{{ ref("fact_sales_line").identifier }}')
)
  and regexp_matches(lower(column_name), 'discount|refund|(^|_)net($|_)|net_sales')
