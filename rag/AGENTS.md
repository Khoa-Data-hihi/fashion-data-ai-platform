# AGENTS.md — rag/

Local rules on top of the root [AGENTS.md](../AGENTS.md). Owner agent: `app-engineer`. Design: docs/design.md §11.

## Rules
- Two indexes: business knowledge (definitions, rules, playbooks, docs) and the product catalog. Output is
  `var/rag/*.parquet` (gitignored); indexes are rebuilt, never committed.
- Local embeddings only (no paid embedding API). No Docker, no cloud storage.
- Business corpus = data definitions (one chunk per column), business rules, glossary, playbooks, docs.
  Never index raw transaction or customer rows.
- Every retrieved chunk returns its source path, so answers can cite it.
- Retrieval must work without `ANTHROPIC_API_KEY`; only the optional Ask AI layer needs it.
- Product search uses `detail_desc` and attributes; `article_id` stays text.
- Add a golden query to `evals/` for each new retrieval behaviour.

## Commands
```bash
uv run ruff check . && uv run pytest tests/unit -q
uv run python rag/build_index.py                       # planned (RAG phase)
```
Skill: `build-mcp-tool` (for `search_knowledge`, `search_articles`).
