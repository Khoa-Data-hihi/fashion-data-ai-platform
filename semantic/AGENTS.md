# AGENTS.md — semantic/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `semantic-steward`. Design: docs/design.md §7.
Format rules: [docs/conventions.md](../docs/conventions.md) sections 5-8.

## Rules
- Every metric has `formula`, `depends_on`, `additivity`, `grain`, `owner`, `status` (`draft|certified|deprecated`).
- `depends_on` names only columns that have a data definition; `column` / `daily_column` must exist in the marts.
- `non_additive` metrics are never exposed to summing tools. Never sum breakdown rows; `'(All)'` is computed.
- Agents use `certified` metrics by default; label `draft` ones.
- Rule values live only in `business_rules.yml` (BR01-BR12) and reach SQL through dbt vars. `proposed` becomes
  `approved` only via a `docs/decisions.md` decision-log row.
- Changing a definition, formula or approved rule needs a change-log entry in `docs/domains/<domain>.md`.
- `price` is a price index, not currency; "net sales" is unavailable (BR01). Weeks are ISO.
- Question trees reference only known metrics and dimensions.
- Metrics start `draft`; `certified` only after the golden questions pass (QA may flip it; you own the file). Only the user approves rules (all twelve are approved; BR11/BR12 on 2026-12-08).
- **Load every YAML you write back** before reporting (`scripts/check_semantic_files.py`).
- Metric keys beyond the basics: `daily_only`, `in_daily_mart` (dimension), `period_notes`, `percent`, `additive_across`, `extra_tables`; see skill `build-metric`.

## Commands
```bash
uv run python scripts/check_semantic_files.py          # exists now
uv run python -m fdp_mcp.server --check
```
Skills: `build-metric`, `build-business-rule`, `build-question-tree`.
