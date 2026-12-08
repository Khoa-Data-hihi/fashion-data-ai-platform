# AGENTS.md — scripts/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `data-engineer`. Design: docs/design.md §2, §7.3, §15.

## Rules
- Scripts are small CLIs: `argparse`, exit code 1 on failure, no hidden state. Run with `uv run python scripts/<name>.py`.
- **Never print, log or write raw H&M rows.** Print counts, hashes and aggregates.
- `fetch_data.py` downloads from Kaggle with the user's own credentials (any of `kaggle auth login`, `KAGGLE_API_TOKEN`, `~/.kaggle/access_token`, legacy `kaggle.json`); never redistribute data or store keys in the repo.
- `hm_schema.py` is the shared source of column names and types; other scripts import it instead of copying.
- `article_id` is text; never deduplicate; weeks are ISO; `as_of_date` = 2020-09-22.
- Check scripts (`check_*.py`) read files only and never write to the warehouse.
- Each script has a unit test that needs no real data (use the synthetic sample).
- Update the table in `scripts/README.md` when you add or rename a script. Fixtures use made-up ids, never real-looking article ids.

## Commands
```bash
uv run python scripts/check_semantic_files.py
uv run python scripts/fetch_data.py --verify           # needs the downloaded data
uv run ruff check . && uv run pytest tests/unit -q
```
