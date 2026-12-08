---
name: ops-verify-and-log
description: Picks and runs the right checks for whatever was just changed in fashion-data-ai-platform (code, dbt, semantic YAML, MCP tools, portal, Airflow DAG, docs, agent setup), saves the raw output to logs/runs/, and writes the entry at the top of logs/build-log.md — with failures and skipped checks stated honestly. Use it at the end of every task, before reporting "done", and whenever a hook printed a warning.
---

# Verify and log

## 1. Pick checks by what changed
| Changed | Run |
|---|---|
| `*.py` anywhere | `uv run ruff check <files>` · `uv run pytest tests/unit -q` |
| `warehouse/dbt/**` | `uv run dbt build --project-dir warehouse/dbt --target sample -s <changed>+` · `uv run python scripts/check_definitions.py` |
| `semantic/**` | **load every YAML you wrote back** (`yaml.safe_load`, or `uv run python scripts/check_semantic_files.py`) · `uv run python -m fdp_mcp.server --check` · golden questions of that domain |
| `mcp_server/**`, `reco/**`, `rag/**` | unit tests · `--check` · `uv run pytest tests/integration -q -k <area>` |
| `apps/portal/**` | unit tests · `uv run pytest tests/ui -q` (Playwright screenshots) |
| `warehouse/orchestration/**` | `python -m py_compile warehouse/orchestration/airflow/dags/*.py` · `pytest tests/orchestration -q` where Airflow is installed |
| `*.md` | `python agentic/tools/check_docs.py` |
| `.claude/**`, `agentic/**`, `AGENTS.md` | `python agentic/tools/check_agent_setup.py` |

Commands that don't exist yet at this phase are **skipped and logged as skipped**, not silently dropped.

## 2. Save raw output
`<command> 2>&1 | tee -a logs/runs/<YYYY-MM-DD>_<task-slug>.txt` (gitignored).

## 3. Write the entry (newest first, under the header of `logs/build-log.md`)
```markdown
## <YYYY-MM-DD> · <Phase N | Design | Fix> · <task>
- **By:** <agent or person>
- **Changed:** <paths>
- **Checks** (raw output: `logs/runs/<file>`):
  - `<command>` → <result, e.g. 42 passed / exit 0 / FAIL: assertion …>
- **Result:** ✅ done | ⚠️ partial | ❌ failed
- **Not checked:** <what and why>   (omit if nothing)
- **Notes / next:** <open issues, owner>
```
A hook warning that isn't fixed makes the result ⚠️ partial. Never write ✅ with a failing or unrun required check.

## 4. Lessons (from Phases 0-4)
- **Load back every YAML you write** (question trees, rules, metrics) before reporting. Two shipped broken (an unquoted `?}` in a flow mapping; `: ` inside an unquoted scalar).
- **Windows:** run Python with `python -X utf8` when output has non-ASCII; `python -I` ignores `PYTHONIOENCODING`, so it will not help there.
- **DuckDB has one writer:** do not run `dbt build` (or dbt tests) while another process holds `warehouse/db/*.duckdb`; wait, or work on a copy of the warehouse.
- **Scale and sample runs:** a scale build writes to its own `--target-path` and its own warehouse file, so a failed run cannot leave a stale `run_results.json` (alert A2 reads it).
- **A result is ⚠️ partial if only the synthetic sample was tested.** Say it in `Result:` and `Not checked:`; real-data runs and real credentials are "not checked", never implied.
- Put counts from the run file in the entry; where a number drifts (node counts, test counts), refer to the run file instead of copying it into docs.
- **After a rate-limit interruption** (HTTP 429, "limit reached"): do not trust the agents' last words. List files changed since the last verify log (`find . -newer logs/runs/<last_verify>.txt`, ignoring `var/` and caches) to see whether anything was saved, re-run the baseline checks, and relaunch the interrupted tasks **from scratch** with the same specs instead of resuming half-written work. Log the interruption (Phase 6, N73-N75).
