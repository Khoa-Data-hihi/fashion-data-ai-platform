# semantic/

The meaning of every number on the platform (docs/design.md section 7).

## Two-part semantics
| Part | Answers | Lives in |
|---|---|---|
| Data definitions | "What is this column?" | dbt YAML next to the models (`warehouse/dbt/models/**/_*.yml`) |
| Semantic layer | "How is this number calculated, and from which columns?" | this folder |

## Files
- `business_rules.yml` - rules BR01-BR12 (active window, new-customer warm-up, visit, channel map, ...). Values live only here and reach SQL through dbt vars; `--check` compares them. Change policy is in the file header.
- `glossary.yml` - business terms; each links to the metrics that use it and the rules that define it.
- `sales/metrics.yml` - sales domain (13 metrics, all certified by golden questions): mart tables, `period_notes` (how to query the `breakdown` column), 8 dimensions, 13 metrics (7 period_base incl. daily-only `lines`, 6 period_ratio) with formula, depends_on, additivity, grain, owner, status.
- `customer/metrics.yml` - customer domain (all certified): 4 dimensions, 10 base metrics + 4 ratios; `extra_tables` documents `mart_customer_cohort`.
- `product/metrics.yml` - product domain (all certified): 5 dimensions, 6 base metrics + 2 ratios; `extra_tables` documents `mart_product_lifecycle`.
- `question_trees/` - KPI trees (`why_sales_changed`, `why_active_customers_changed`, `why_online_share_changed`, `why_new_customers_changed`, `why_assortment_concentration_changed`, `where_reco_underperforms`).
- `reco/metrics.yml` - reco domain (draft): offline evaluation of the recommenders per evaluation run; 4 dimensions (`model`, `age_band`, `activity_level`, `customer_type`), 6 stored non-additive metrics (customers_evaluated, map_at_12, recall_at_12, coverage, repurchase_share, lift_vs_popularity_map). No daily table (`tables.daily` omitted); periods are evaluation runs, so time-comparison RCA does not apply. Tree `where_reco_underperforms` is a single-run segmentation.

Check: `python scripts/check_semantic_files.py` (or `uv run python ...`).

## How to add
- **Rule:** skill `build-business-rule`. Start as `proposed`, add the dbt var and a test name `assert_brNN_<slug>`, then approve via a decision-log row.
- **Metric:** skill `build-metric`. Start as `draft`; `certified` only after every golden question that names it passes (QA proposes or flips the status, you own the file). Load the YAML back before reporting. Reference rule ids in its description.
- **Glossary term:** add an entry with `rule_refs` that exist in `business_rules.yml`.
- Trees: `build-question-tree`. Before reporting: `ops-verify-and-log`.

Price is always a price index, never currency.
