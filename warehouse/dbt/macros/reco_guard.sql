{#
  Fresh-warehouse guard for the reco domain (on-run-start hook in dbt_project.yml).
  The tables of schema `reco` are written by Python (reco.baselines, reco.evaluate), not by dbt, which only declares them
  as sources. If the schema or a table does not exist yet (fresh warehouse, CI), this hook creates it EMPTY with the same
  typed DDL as reco/store.py, so the reco marts build (empty) and `dbt build` of the whole project passes.
  Idempotent: `if not exists` never touches tables that already hold results. Keep the DDL in step with reco/store.py DDL.
#}
{% macro ensure_reco_sources() %}
{% if execute %}
    {% do run_query("create schema if not exists reco") %}
    {% do run_query("create table if not exists reco.reco_predictions (customer_id varchar, rank integer, article_id varchar, score double, reason varchar, model varchar, as_of_date date)") %}
    {% do run_query("create table if not exists reco.reco_eval (run_id varchar, model varchar, segment_type varchar, segment varchar, customers bigint, map_at_12 double, recall_at_12 double, coverage double, repurchase_share double, evaluated_at timestamp, cutoff_date date, validation_start date, validation_end date)") %}
    {% do run_query("create table if not exists reco.reco_runs (run_id varchar, kind varchar, as_of_date date, cutoff_date date, params_json varchar, created_at timestamp, code_version varchar)") %}
{% endif %}
{% endmacro %}
