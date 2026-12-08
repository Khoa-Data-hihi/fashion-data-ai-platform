---
name: build-business-rule
description: Adds or changes a business rule (BR-xx) in semantic/business_rules.yml of fashion-data-ai-platform — the company-specific choices an agent cannot guess, such as active-customer windows, new-customer warm-up, visit definition, channel mapping, age bands, launch dates — and wires it to a dbt var, the metrics that use it and a test. Use it whenever someone says "we count X as…", "active means…", "exclude…", or when a threshold appears in SQL or a metric description without a rule behind it.
---

# Build a business rule

Rules are the "business notebook": without them an agent guesses, e.g. 30 vs 90 days for "active".

## Entry format (docs/design.md §7.6)
```yaml
- id: BR13                       # next free number; never reuse ids
  name: <short name>
  rule: <one sentence a business user would agree with>
  value: {<key>: <value>}
  why: <reason, including data limitations>
  used_by: [<metric ids>]
  enforced_by: {dbt_var: <var name>, test: <test path or name>}
  status: proposed | approved
```

## Steps
1. Write the entry as `proposed`. State the data limitation honestly if there is one (e.g. BR01 — no net sales possible).
2. Add/update the dbt var in `warehouse/dbt/dbt_project.yml` with a comment `# BR11 — see semantic/business_rules.yml`.
   Replace any hard-coded threshold in SQL with the var.
3. Reference the rule id in the descriptions of the metrics in `used_by`.
4. Ask `qa-eval-engineer` for a test that fails if the rule is broken.
5. `uv run python -m fdp_mcp.server --check` — rule value and dbt var must match.
6. Approval: a person approves; add a decision-log row (`docs/decisions.md`) and set `status: approved`. **An agent never approves.** Until then the rule stays `proposed` (BR11 and BR12 stayed proposed until a person approved them), and docs must say so.
   Changing an **approved** rule also needs a change-log line in each affected `docs/domains/<d>.md`.

Current state: BR01–BR10 approved on 2026-12-07; BR11 (preferred channel) and BR12 (top-article share) approved on 2026-12-08; BR05 has `confirmed: false` (assumed mapping; results carry a caveat automatically).

## Conventions learned
- **Rule test naming:** `assert_brNN_<slug>` in `warehouse/dbt/tests/<domain>/`; it recomputes the rule from silver. If the test is not written yet, mark the rule `planned` instead of naming a test that does not exist.
- **Var test:** the dbt var must equal the rule value (`tests/unit/test_rules_match_dbt_vars.py`; add the new var to the rule-vs-var check in `registry.py`). A second parameter goes in a second var and a comment.
- **Wording:** keep the wording true to the approved value (BR03 said "6 months" for a start date 5.4 months after the data start; the wording was fixed, not the approved value).
- **Load the YAML back** after every edit (`uv run python scripts/check_semantic_files.py`): a `: ` inside an unquoted scalar broke `business_rules.yml` once.
- Record `assumptions`, `confirmed: false` and `confirm_with` when a value cannot be confirmed without real data.
