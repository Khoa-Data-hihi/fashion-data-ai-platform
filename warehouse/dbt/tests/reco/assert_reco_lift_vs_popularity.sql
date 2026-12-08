{{ config(tags=['reco']) }}
{# lift_vs_popularity_map = map_at_12 / popularity map_at_12 of the same run, breakdown and segment: 1 for popularity itself. #}
select m.run_id, m.model, m.breakdown, m.age_band, m.activity_level, m.customer_type
from {{ ref('mart_reco_metrics_period') }} as m
left join {{ ref('mart_reco_metrics_period') }} as pop
    on pop.run_id = m.run_id and pop.model = 'popularity' and pop.breakdown = m.breakdown
   and pop.age_band = m.age_band and pop.activity_level = m.activity_level and pop.customer_type = m.customer_type
where (m.model = 'popularity' and pop.map_at_12 > 0 and abs(m.lift_vs_popularity_map - 1) > 1e-9)
   or (m.model <> 'popularity' and coalesce(pop.map_at_12, 0) > 0 and abs(m.lift_vs_popularity_map - m.map_at_12 / pop.map_at_12) > 1e-9)
   or (coalesce(pop.map_at_12, 0) = 0 and m.lift_vs_popularity_map is not null)
