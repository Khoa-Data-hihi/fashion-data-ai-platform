# Playbooks

Owner: `business-analyst`. Short guides for recurring "something moved, what now?" situations. Each playbook gives the trigger, the first checks (tool, metric, period compare), the question tree to follow, how to read the result, labelled hypotheses, what not to conclude and next actions. They are indexed for search (`search_knowledge`) and linked to the analysis skills.

| Playbook | Situation | Question tree | Skill |
|---|---|---|---|
| [sales-dropped](sales-dropped.md) | `sales` fell | `why_sales_changed` | `analysis-why-sales-changed` |
| [online-share-jumped](online-share-jumped.md) | `online_share` moved by many points | `why_online_share_changed` | `analysis-weekly-business-review` |
| [new-customers-fell](new-customers-fell.md) | `new_customers` fell | `why_new_customers_changed` | `analysis-customer-cohort-review` |
| [assortment-concentration-rose](assortment-concentration-rose.md) | `top1pct_concentration` rose | `why_assortment_concentration_changed` | `analysis-assortment-review` |
| [recommendations-underperform](recommendations-underperform.md) | blend at or below popularity | `where_reco_underperforms` | `analysis-reco-diagnostics` |
| [data-looks-wrong](data-looks-wrong.md) | a number is implausible | none | `analysis-data-health` |

## Conventions
- Metric ids, rule ids (`BR01` to `BR12`) and tool names appear in backticks exactly as in the semantic layer.
- Everything about the data comes from tools. Statements about fashion retail are labelled hypotheses.
- Always: gross sales in price index (`BR01`), channel mapping assumed (`BR05`), no web data, no causal claims.
- Reports from the skills go to `docs/reports/` as drafts with evidence for every number.
