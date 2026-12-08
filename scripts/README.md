# scripts/

Small command-line tools. Run with `uv run python scripts/<name>.py` (on Windows add `-X utf8` for non-ASCII output). Never print raw H&M rows.

| Script | Purpose | State |
|---|---|---|
| `hm_schema.py` | Shared column names and types of the three source files | exists; imported by the other scripts and tests |
| `fetch_data.py` | Downloads the three Kaggle CSVs, converts to Parquet, writes `warehouse/data/snapshot.json`; `--verify` checks hashes. Accepts any Kaggle auth method (`kaggle auth login`, `KAGGLE_API_TOKEN`, `~/.kaggle/access_token`, legacy `kaggle.json`) | exists; tested with mocks only, **not yet run against the real service** (no credentials) |
| `make_sample.py` | Builds the synthetic sample in `warehouse/data/sample/` | exists |
| `profile_data.py` | Profiles a source (`--source raw` or the sample): row counts, dates, duplicates, channel behaviour, orphans; aggregates only | exists; only the sample was profiled |
| `check_semantic_files.py` | Validates `semantic/` YAML files (rules, glossary, question trees); run it after editing `semantic/` | exists |
| `check_definitions.py` | Fails if a silver, gold or mart column lacks a data definition (reads `warehouse/dbt/target/manifest.json`) | exists; coverage 100% on the sample build |
| `build_data_dictionary.py` | Generates `docs/data-dictionary.md`; `--diagram` refreshes the Mermaid block in `warehouse/dbt/README.md` | exists |
| `refresh.ps1`, `run_portal.ps1`, `check.ps1` | Windows helpers: rebuild, start the portal, run all checks | planned (Phases 2-7) |

Agent-setup checks live elsewhere: `python agentic/tools/check_docs.py`, `python agentic/tools/check_agent_setup.py`.
Local rules for agents: [AGENTS.md](AGENTS.md).
