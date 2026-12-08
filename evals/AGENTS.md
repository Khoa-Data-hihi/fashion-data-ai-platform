# AGENTS.md — evals/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `qa-eval-engineer`. Design: docs/design.md §14.6, §11.

## Rules
- Golden questions: `evals/<domain>/golden_questions.yml`. Each has an id, the question, the tool (or
  metric/period) it must use, and the expected value or property, with tolerance.
- Expected values are **aggregates** computed at test time by `check_sql` over the **silver** tables (never marts or facts); rule values are placeholders from the dbt vars, never literals. Never paste raw rows.
- `status: certified` is set only after every question naming the metric passes (comment `# certified <date> by golden questions <ids>`); prove the questions can fail with a mutation in a temp copy.
- Check the path, not just the number: right metric, `certified` status, "price index" wording, `'(All)'` row
  used for totals, and a refusal for what cannot be answered (for example net sales, regional split).
- The Ask AI eval (`evals/ask_ai/`) runs only with `ANTHROPIC_API_KEY` and is a manual workflow; it never runs in default CI.
- A new metric or tool comes with at least one golden question.
- Reports go to `var/evals/` (gitignored); the summary goes into the build log.

## Commands
```bash
uv run pytest tests/integration -q -m integration     # golden-question runner (format: evals/README.md)
uv run python evals/run_ask_ai_eval.py                 # planned; needs an API key
```
Skill: `build-eval-case`.
