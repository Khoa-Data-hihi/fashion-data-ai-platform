# tests/

| Layer | Folder | Needs | Status |
|---|---|---|---|
| Unit | `unit/` | Nothing (no data, no network) | exists |
| Integration | `integration/` | A built warehouse (sample or full) | exists: MCP checks, golden questions (sales, customer, product, analytics, reco, reco_tools), certified gate, reco gate (A10), mutation proofs, alert causes, problem-statement coverage, search goldens + mutation proofs, skill golden runs, Ask AI QA set (fake askers), tool inventory |
| UI | `ui/` | Playwright browsers and the portal | planned: phase 7 |
| Orchestration | `warehouse/orchestration/` | Airflow in WSL2; skipped otherwise | exists |

## Run
```bash
uv sync
uv run ruff check .
uv run pytest tests/unit -q            # always
uv run pytest tests/integration -q -m integration   # after dbt build; skipped without the warehouse
uv run pytest -m ui -q                 # Playwright, planned
```

## Markers (set in `pyproject.toml`)
- `integration`: needs a built warehouse.
- `ui`: Playwright browser tests.

## Integration and golden questions
- `integration/test_golden_questions.py` loads `evals/*/golden_questions.yml` (format and path syntax: [../evals/README.md](../evals/README.md)),
  calls each tool function (query tools and the analysis tools, with `require_certified=False`) and compares with SQL run on silver,
  one test id per question: `domain::id`. SQL placeholders (`{active_window_days}` ...) are filled from `warehouse/dbt/dbt_project.yml` vars; the recommender
  parameters (`{reco_cutoff}`, `{popularity_window_days}` ...) come from `reco/config.yml`. Phase 5 runner features: SQL fragments `<<name>>`
  (`evals/reco/fragments.yml`), `pick:` (a customer chosen by SQL, `{pick_<name>}`; failures show only the first 8 characters of an id),
  `expect.sql_true`, `expect.in_range`, `expect.only_hash_ids` and the `customers` tools (`recommend_for_customer`, `get_customer_profile`).
- `integration/test_mutation_proofs.py` runs the golden runner in a subprocess against a temp mutation (semantic copy with a changed
  `column`, or `mutation_rca_scale.py`, a plugin that scales the RCA shares by 1.01; Phase 5 adds reco `map_at_12` read from `recall_at_12` and
  `mutation_profile_lines.py`, a plugin that makes `get_customer_profile` report one line too many) and checks the right questions fail (about 4 min in all).
- `integration/test_reco_gate.py`: the real reco statuses are enforced by default, and alert A10 runs (not `skipped`) in the default certified-only mode
  now that the reco metrics are certified.
- `integration/test_problem_statement_coverage.py` needs no warehouse: every `answerable: yes` question of `docs/problem-statement.md`
  must be referenced by a golden question (`covers: [Qxx]`); ids that no tool can answer yet sit in an explicit allowlist with strict xfail (empty since phase 6: Q16 and Q22 are covered by the search goldens).
- Phase 6 (search, skills, Ask AI):
  - `evals/search/golden_questions.yml` runs in the same runner (`-k "search::"`); retrieval expectations (`top_k_contains`, `rank_of_at_most`, `all_equal`, `all_match`,
    `all_rows_match_filter`, `min_precision`) are documented in [../evals/README.md](../evals/README.md); a question is skipped when the RAG index is not built.
    `integration/test_search_mutation_proofs.py` (about 1 min) runs the `search::` questions under in-memory plugins (`mutation_search_*.py`) that ignore the filters, ignore `kind`,
    return the input article or return unrelated neighbours, and requires the right questions to fail.
  - `integration/test_skill_golden_runs.py`: pre-check, key numbers against fresh tool calls, sections / `data_through` / synthetic caveat for the six skill reports, plus mutation proofs on
    temp report copies and the regression test of the fixed absolute-tolerance defect.
  - `unit/test_ask_ai_eval.py` (scorer with fake answers, hallucinated number, bar, runner skips without a key) and `integration/test_ask_ai_qa_set.py` (every `check_tool` resolves,
    scripted fake askers through the whole pipeline). The real Ask AI eval (`evals/run_ask_ai_eval.py`) needs a key and has never been run.
  - `integration/test_tool_inventory.py`: tools registered in the server == tools `implemented` in docs/design.md section 8 == tools used by at least one golden question.
- `integration/test_alert_causes.py` holds a strict xfail for a known defect (alert causes for customer and product domains).
- `integration/test_certified_gate.py` checks that default calls serve certified metrics and refuse draft ones
  (temp copy of `semantic/` through `FDP_SEMANTIC_DIR`, plus the real statuses).
- Warehouse: `FDP_DUCKDB_PATH`, else `FDP_TARGET` (`sample` default, `full`). Opened read-only; never run `dbt build` while tests run.
- One test: `uv run pytest tests/integration/test_golden_questions.py -q -k gq_units_ltd_total`; one domain: `-k "customer::"`.

Fixtures and expected outputs use synthetic data only, never real H&M rows. Rules for agents: [AGENTS.md](AGENTS.md).
