---
name: build-data-definitions
description: Writes or reviews the data definitions (data dictionary) of fashion-data-ai-platform — the dbt YAML description, data_type and meta (business_name, unit, allowed_values, source_column, caveat, pii) for every silver and gold dim/fact column, plus the generated docs/data-dictionary.md. Use it whenever a model or column is added or renamed, when check_definitions.py fails, when someone asks "what does this column mean", or to review definitions for clarity.
---

# Data definitions

Definitions answer "what *is* this column?" — not how a metric is calculated (that's the semantic layer).
Agents read them through `describe_table` / `describe_column`, so vague text produces vague answers.

## Template (docs/design.md §7.1)
```yaml
- name: <column>
  data_type: <duckdb type>
  description: <one or two sentences: what it is, its grain, anything surprising>
  meta:
    business_name: <how a business user says it>
    source_column: <column in the Kaggle CSV, or "derived">
    unit: <price index | count | days | …>          # if numeric
    allowed_values: [..]                            # if categorical; add accepted_values test
    caveat: <limits a reader must know>             # if any
    pii: <false | pseudonymised>
```
Model level: `description` + `meta: {grain, source_file, owner}`.

## Writing good definitions
- Say what a value **means**, then what it **doesn't**: "Scaled price of one unit. Not real currency."
- Put data quirks where they bite: duplicates are real units (transactions), nulls in `age`, channel mapping pending/confirmed (BR05).
- Derived columns name their rule: "Age band per BR07".
- Use the business terms from `semantic/glossary.yml`; if a term is missing, ask `semantic-steward` to add it.
- Never paste example raw values from the H&M data; use allowed-value lists or synthetic examples.

## Checks
1. `uv run dbt parse --project-dir warehouse/dbt` (YAML valid).
2. `uv run python scripts/check_definitions.py` — 100% coverage for silver and gold dims/facts.
3. `uv run python scripts/build_data_dictionary.py` — regenerate `docs/data-dictionary.md`.

Review mode (semantic-steward): read each changed definition and flag ones a new analyst could misread.
