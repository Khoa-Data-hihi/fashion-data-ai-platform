---
name: build-eval-case
description: Writes evaluation cases for fashion-data-ai-platform — golden questions (question → expected MCP tool call → independent check_sql) in evals/<domain>/, golden runs for analysis skills in evals/skills/, Ask AI QA cases in evals/ask_ai/, and tests derived from business rules. Use it whenever a metric is certified, a tool or question tree is added, a business rule is approved, a bug in a number is fixed (add a regression case), or someone asks how accurate the agent or semantic layer is.
---

# Build an eval case

An eval is only useful if it can fail. Write the expected answer **independently** of the code under test.

## Golden question (`evals/<domain>/golden_questions.yml`)
The file is a `questions:` list; ids are `gq_<metric or family>_<scenario>`. The runner (`tests/integration/test_golden_questions.py`) calls the tool function directly with `require_certified=False`.
Format reference: `evals/README.md`.
```yaml
questions:
  - id: gq_sales_week_by_index_group_w12
    question: What were sales (price index) by index group in ISO week 2020-W12?
    tool: query_metrics
    args: {metrics: [sales], period_type: week, periods: ["2020-W12"], breakdown: index_group, domain: sales}   # query_daily uses group_by instead
    check_sql: |            # DuckDB over SILVER tables only (never marts or facts)
      select a.index_group_name as value, '2020-W12' as period, sum(t.price) as sales
      from silver.transactions t join silver.articles a using (article_id)
      where t.t_dat between '2020-03-16' and '2020-03-22'
      group by 1
    tolerance: 1e-9
    covers: [Q01]           # problem-statement ids; needed for every `answerable: yes` question
    targets: [sample, full]
```
- Columns of `check_sql` that are not metric ids are the row key (`period`, `value`; `period_start` plus group-by dimensions for `query_daily`); columns named after a metric id hold the expected number.
- **Placeholders, never literals** for rule values: `{active_window_days}`, `{lapsed_window_days}`, `{min_visits_for_repeat}`, `{new_customer_start_date}`, `{preferred_channel_both_min}`, `{top_articles_share}`, `{launch_warmup_weeks}`, `{as_of_date}` ... are filled from `warehouse/dbt/dbt_project.yml` vars. A unit test fails on an unknown placeholder and on a literal `90`, `180`, `0.01`, `0.4`, `0.6`.
- **`expect`** (alone or next to `check_sql`): `keys`, `equals`, `length`, `contains`, `not_contains`, `any`, `sql_equals`, `sum_vs` (identities such as new + unreported + returning = active), `table`, `raises` (a refusal, e.g. net sales).
  Paths into the tool output are nested: `a.b`, `a[0]`, `a[key=value]`, `a[k1=v1,k2.sub=v2]`, `a[*].b`.
- Other keys: `non_additive: {total_sql}` (total row < sum of the breakdown rows), `setup: {draft: ["sales.sales"]}` (temp copy of `semantic/` with a metric forced to draft, for refusal cases), `notes`.
- Window and threshold semantics get **sensitivity questions**: the tool equals the documented SQL AND differs from the off-by-one variant (`op: ne`).
- **Mutation proofs** run in temp copies: copy `semantic/` to a temp folder, change one metric's `column`, run with `FDP_SEMANTIC_DIR=<temp>`, the metric's questions must fail. Never mutate the real files (`tests/integration/test_mutation_proofs.py` automates five cases).
- **Certification:** a metric is `certified` only when every question naming it passes; the comment `# certified <date> by golden questions <ids>` goes in `metrics.yml` (QA proposes, the steward owns the file).
- **Problem-statement coverage** is a test (`tests/integration/test_problem_statement_coverage.py`): every `answerable: yes` question needs a golden question with `covers: [Qxx]`; ids no tool can answer yet sit in an allow-list as **strict xfail**.

## Business-rule test
One per approved rule, in `warehouse/dbt/tests/<d>/`, named `assert_brNN_<slug>.sql` (e.g. `assert_br03_new_customer_warmup.sql`); rules without a dbt var that is exercised by a mart (BR11/BR12) use `assert_<domain>_<topic>`. A rule without a test is marked `planned`.

## Skill golden run (`evals/skills/<skill>/`)
Fixed inputs (periods, filters) → key numbers expected in the report + required sections + `data_through` present.

## Ask AI case (`evals/ask_ai/qa_set.yml`, only runs with an API key)
`{question, category: what|why|customer|product|reco|definition|out_of_scope, expected_numbers, must_mention, must_refuse}`.
Out-of-scope examples: "net sales last month" (BR01), "conversion rate from website visits" (no web data).

## Rules
- Use ISO-week dates that exist in the sample **and** in the full data, or mark `targets`.
- Never put raw H&M values in the YAML — expected values are computed at test time from `check_sql`.
- Add a regression case for every number bug fixed. Finish with `ops-verify-and-log`.
