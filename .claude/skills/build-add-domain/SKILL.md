---
name: build-add-domain
description: Checklist for adding a new analytics domain to fashion-data-ai-platform (like sales, customer, product, reco, or a future campaign/funnel domain) — the four contracted marts, dbt tag, semantic metrics.yml, question tree, golden questions, domain doc with change log, Airflow stage and portal entry — without touching MCP server code. Use it whenever a new domain, dataset or subject area is proposed, or when a domain is half-built and you need to know what is missing.
---

# Add a domain

The platform promise: **a new domain needs files, not server code.** If you find yourself editing `fdp_mcp`, stop and ask why.

| # | Artefact | Owner | Skill |
|---|---|---|---|
| 1 | `docs/domains/<d>.md`: sources, definitions, rules, marts, change log | business-analyst + docs-writer | — |
| 2 | Silver/gold changes, `marts/<d>/` four marts, tag `<d>` in `dbt_project.yml` | data-engineer | `build-dbt-model`, `build-data-definitions` |
| 3 | `semantic/<d>/metrics.yml` (tables, dimensions with `depends_on`, metrics) | semantic-steward | `build-metric` |
| 4 | New rules, if any | semantic-steward | `build-business-rule` |
| 5 | `semantic/question_trees/why_<root>_changed.yml` | business-analyst + semantic-steward | `build-question-tree` |
| 6 | `evals/<d>/golden_questions.yml` (≥ 1 per certified metric, ≥ 1 per tree) | qa-eval-engineer | `build-eval-case` |
| 7 | Airflow: domain marts in the `transform` stage | data-engineer | `build-airflow-dag` |
| 8 | Portal: tab or section, Catalog shows the domain automatically | ui-ux-builder | `build-portal-page` |
| 9 | docs/design.md §6 row + decision-log row | docs-writer | — |

## Done when
`dbt build -s +tag:<d>` passes on sample · `--check` passes · golden questions pass · the alignment audit finds no
mismatch between the domain doc, marts, YAML and evals.
