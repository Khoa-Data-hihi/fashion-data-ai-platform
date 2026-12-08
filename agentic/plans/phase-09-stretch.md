# Phase 9 — Stretch (pick from the backlog)

**Goal:** add depth where it shows the most skill. Pick one item at a time from docs/design.md §18 Backlog.
**Entry criteria:** Phase 8 ✅. The user picks the item.
**Agents:** depends on the item; the main session uses `run-phase` with an ad-hoc plan copied from this template.

## Candidate items → lead agent → skills
| Item | Lead | Skills |
|---|---|---|
| Analysis lab pages (§12.1: correlation, regression, K-means, what-if, observational "A/B") | `business-analyst` + `ui-ux-builder` | `build-analysis-skill`, `build-portal-page` |
| LightGBM ranker for recommendations | `app-engineer` | `optimize-performance`, `build-eval-case` |
| dunnhumby `campaign` domain (CC0) | `data-engineer` + `semantic-steward` | `build-add-domain` |
| Demand forecast by garment group | `app-engineer` | `build-metric`, `build-eval-case` |
| Free hosted demo on the sample (native Python runtime) | `app-engineer` | `ops-verify-and-log` |
| Postgres as a second dbt target | `data-engineer` | `build-dbt-model` |
| Weekly narrative briefing prompt | `business-analyst` | `build-analysis-skill` |

## Template for an ad-hoc plan
Copy any phase plan's structure: Goal · README sections · Entry criteria · Agents · Steps table · Checks · Airflow · Done when · Kickoff prompt.
Every item ends with the usual gates: verify → review → alignment audit → docs + retro → build-log entry.

## Kickoff prompt
```text
Use the run-phase skill. Write agentic/plans/phase-09-<item>.md from the template in phase-09-stretch.md for "<item>", show it to me, then execute it after I approve.
```
