---
name: build-metric
description: Adds or changes a metric in the fashion-data-ai-platform semantic layer (semantic/<domain>/metrics.yml) — kind (period_base / period_ratio), formula, depends_on silver columns, additivity, grain, owner, status, mart column, golden question and change-log entry. Use it whenever someone asks for a new KPI, a ratio, a renamed metric, a different formula, or when a dashboard or agent needs a number that isn't in the catalog yet.
---

# Build a metric

## Decide first
- **Does it already exist** under another name? Search `semantic/*/metrics.yml` and the glossary. Prefer reusing.
- **Kind:** stored in the mart (`period_base`) or computed at query time from two base metrics (`period_ratio`)?
- **Additivity:** `additive` (sums over days/segments), `non_additive` (distinct counts), `ratio`.
  This decides which mart holds it: additive → also `daily_column` in `metrics_daily`; non-additive → `metrics_period` only.
- **Rules:** which BR-xx does it use (e.g. active window BR02, new-customer warm-up BR03)? Reference them in the description.

## YAML (docs/design.md §7.2)
```yaml
<metric_id>:
  kind: period_base | period_ratio
  column: <mart column>            # period_base
  daily_column: <column>           # only if additive
  daily_only: true                 # optional: column exists only in the daily mart (e.g. lines)
  numerator: <metric>              # period_ratio
  denominator: <metric>            # period_ratio
  percent: true                    # optional: a fraction displayed x 100
  label: <Business name>
  unit: <price index | customers | % | …>
  formula: <readable formula over silver columns>
  depends_on: [silver.<table>.<column>, …]
  additivity: additive | non_additive | ratio
  additive_across: [<dimension ids>]   # optional: a non_additive metric may be summed across these dimensions only
  grain: [day, <dims>]
  owner: analytics
  status: draft                    # draft -> certified only after EVERY golden question naming it passes
  description: <what it measures, rules used, caveats>
```

## Steps
1. Request the mart column from `data-engineer` (exact name, type, additivity) if it doesn't exist.
2. Add the YAML entry as `draft`.
3. `uv run python -m fdp_mcp.server --check` must pass (depends_on resolves to defined columns; column exists in mart).
4. Ask `qa-eval-engineer` for golden questions with independent `check_sql` (silver only). **Certify only after they pass**: set `status: certified` and add the comment
   `# certified <date> by golden questions <first_id>..<last_id> (<n> passing)`. QA proposes (or makes) the flip; the file stays the steward's. Never certify on a hunch.
5a. Load the YAML back (`yaml.safe_load` / `scripts/check_semantic_files.py`) before reporting.
5. Add a dated line to the change log in `docs/domains/<domain>.md` (`sales`, `customer`, `product` exist). If it changes the meaning of an existing metric, also a decision-log row.

Finish with `ops-verify-and-log`.

## Keys and what they mean (as used in `semantic/*/metrics.yml`)
- File: `domain`, `tables` (`period`, `daily`, `periods`, `status`), `period_notes`, `extra_tables` (cohort, lifecycle: documented only), `dimensions`, `metrics`.
- Dimension: `column` = the dimension id = the mart column (`index_group`, not `index_group_name`); `in_daily_mart: false` = period mart only; `depends_on` = the silver column.
- `additive_across`: dimensions across which a `non_additive` metric still adds up (a customer has one `age_band`, so `active_customers` adds up across age bands, never across weeks).
  Without it a non-additive metric is never summed. Declare it only if a dbt test proves it (`assert_<domain>_dimension_additivity`).
- Period mart rows are selected with the `breakdown` column; document the rule in `period_notes`.
