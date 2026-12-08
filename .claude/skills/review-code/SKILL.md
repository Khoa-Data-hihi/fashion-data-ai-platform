---
name: review-code
description: Review checklist and report format for fashion-data-ai-platform changes — correctness, SQL safety, semantic consistency, data-privacy (no raw H&M rows), performance, tests and conventions. Use it when reviewing a diff, a phase, a PR, or before handing work back, and whenever someone asks "is this right / safe / good enough?".
---

# Review code

## Checklist (look for a concrete failure scenario for each)
**Correctness**
- Non-additive metrics summed (days, segments); ratios averaged instead of recomputed; `'(All)'` built by summing.
- ISO-week edges (year boundary 2019-W01, 2020-W53), `as_of_date` partial periods, BR03 warm-up respected.
- `article_id` as text everywhere; transactions not deduplicated.

**SQL & data safety**
- No SQL from user/LLM input; identifiers from validated YAML only; values bound as parameters.
- DuckDB opened `read_only=True` outside warehouse/dbt/reco writers.
- No raw H&M rows in logs, reports, fixtures, screenshots, errors.

**Semantic consistency**
- Thresholds via dbt vars matching `semantic/business_rules.yml`; new columns have definitions; metrics have `depends_on`.

**Tests**
- New behaviour has a test that would fail without the change; numbers have golden questions.

**Performance & clarity**
- Unbounded result sets, per-call heavy aggregation, N+1 queries; dead code, duplicated logic, unclear names.

## Report format
```
## Review — <scope> — <date>
### Blockers / Major / Minor / Nits
- [severity] path:line — problem. Scenario: <inputs → wrong result>. Fix: <suggestion>.
### Checked and fine
- …
```
Don't report style opinions as bugs; don't invent scenarios you can't support from the code.
