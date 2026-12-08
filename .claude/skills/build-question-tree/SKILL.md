---
name: build-question-tree
description: Designs a business question tree (semantic/question_trees/<id>.yml) for fashion-data-ai-platform — splits a "why did X change?" question into a KPI decomposition and ordered drill-down branches (channel, product hierarchy, customer segment) with a stop rule, so analyze_rca, analysis skills and the Question board give checkable answers. Use it whenever a recurring "why" question appears, when an analysis wanders without structure, or when adding an RCA path for a new metric.
---

# Build a question tree

A vague question gets a vague answer. A tree fixes the order of investigation so two analysts (or agents) reach the same numbers.

## Format (docs/design.md §7.5)
```yaml
id: why_<metric>_changed
question: Why did <metric> change between two periods?
root_metric: <metric id>
decompose: [<driver metrics whose product/sum equals the root>]   # optional KPI split
branches:
  - {by: <dimension>, question: <plain-language question>}
stop_when: a branch explains at least 80% of the change, or depth reaches 3
```

## Designing it (business-analyst)
1. Start from the decision someone will make with the answer — the branches should point at levers (channel, assortment, customer segment).
2. `decompose` only with drivers that multiply or add up to the root exactly (Sales = Customers × Visits/Customer × Items/Visit × Avg price).
   If they don't reconcile, leave `decompose` out.
3. Order branches from the biggest expected lever to the smallest; max 4–5 branches.
4. Respect data limits: no region (hashed postal code), no web funnel, no discounts.

## Validating it (semantic-steward)
- Every `root_metric`, `decompose` item and `by` dimension exists in the domain YAML (`--check` enforces).
- Ratio roots: the RCA must use mix-vs-rate, not segment sums.
- Add one golden question per tree (`build-eval-case`), e.g. "why did sales change between ISO weeks 2020-W10 and 2020-W14?".
