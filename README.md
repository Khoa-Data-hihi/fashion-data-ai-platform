# fashion-data-ai-platform

[![CI](https://github.com/Khoa-Data-hihi/fashion-data-ai-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Khoa-Data-hihi/fashion-data-ai-platform/actions/workflows/ci.yml)

A local-first, $0 data and AI platform for fashion e-commerce analytics: a DuckDB warehouse built with dbt, a governed
semantic layer, an MCP server, a web portal and baseline recommendations. It is shaped for the
[H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations)
dataset.

**Everything in this repository runs on a synthetic sample** (about 195,000 generated sales lines). It has not been run
on the real H&M data, so no number here is a fact about H&M.

## The question it answers

*Why did sales change between two weeks?* The answer splits the change into customers, visits, basket size and price,
then shows which channel, product group and age band moved. The same governed numbers serve the portal and AI agents.

![Question board: why sales changed between two weeks](docs/images/portal/question-board.png)

## Architecture

```mermaid
flowchart LR
  P["Parquet<br/>(synthetic sample)"] --> D["dbt on DuckDB<br/>silver, gold, marts"]
  D --> S["Semantic layer<br/>metrics, rules, question trees"]
  R["Recommender<br/>MAP@12"] --> D
  D --> R
  S --> M["MCP server<br/>read-only, no client SQL"]
  G["Search index"] --> M
  M --> W["Web portal"]
  M --> A["AI agents<br/>(Claude Desktop / Code)"]
```

## What to look at

| What it shows | Where to check it |
|---|---|
| Warehouse that keeps numbers meaningful | One row per unit sold, never deduplicated ([fact_sales_line](warehouse/dbt/models/gold/facts/fact_sales_line.sql)); distinct customers recomputed per period instead of summed; [lineage](warehouse/lineage.md); [data dictionary](docs/data-dictionary.md) |
| Independent verification | [Golden questions](evals/sales/golden_questions.yml) compare tool answers with SQL written directly against silver |
| Pipeline that recovers | [resume_test.py](scripts/resume_test.py) kills the pipeline mid-write, re-runs it and compares with an uninterrupted run |
| Honest model evaluation | Time-based hold-out and baselines in [reco/](reco/README.md); the blend does **not** beat age-band popularity on the sample |
| Working with AI agents | [Agent setup](agentic/README.md): instructions, skills, subagents, warn-only hooks |

## Run the demo

Needs Python and [uv](https://docs.astral.sh/uv/). No account, API key or cloud service.

```bash
uv sync --all-groups --all-extras
mkdir -p warehouse/db

# warehouse, recommendations, then a second build so the recommendation marts are filled
uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target sample
uv run python -m reco.baselines
uv run python -m reco.evaluate
uv run dbt build --project-dir warehouse/dbt --profiles-dir warehouse/dbt --target sample

# search index, checks, portal
uv run python -m rag.build_index          # downloads a small embedding model once
uv run python -m fdp_mcp.server --check
uv run uvicorn apps.portal.main:app       # http://localhost:8000
```

Then follow the [five-minute demo](docs/demo.md). The MCP server is declared in [.mcp.json](.mcp.json).
Ask AI is optional and hidden unless `ANTHROPIC_API_KEY` is set. On Windows, set `PYTHONUTF8=1` if console output fails.

## Verification status

**Run locally** on 2026-12-08, Windows, on a clean export of the repository with an empty warehouse, following the steps of
[ci.yml](.github/workflows/ci.yml) (the secrets scan is not included):

| Check | Result |
|---|---|
| `dbt build` (models and tests) | 336 passed, 0 errors |
| Unit tests | 674 passed, 5 skipped (they need a built dbt manifest) |
| Integration tests and golden questions | 590 passed, 1 skipped, 1 expected failure |
| Portal UI tests (Playwright) | 124 passed |
| Interrupted-pipeline recovery | passed |
| Data definition coverage | 100% of columns |

The same steps run on GitHub Actions (Ubuntu) on every push; the badge at the top shows the latest result.

**Not verified yet:** the real H&M data, Airflow on a real scheduler, and Ask AI against
the real API (its evaluation is skipped, not passed).

## Documentation

[Design](docs/design.md) · [Status by phase](docs/status.md) · [Decision log](docs/decisions.md) ·
[Portal tour](apps/portal/README.md#portal-tour) · [Playbooks](docs/playbooks/README.md) ·
[Conventions](docs/conventions.md)

The data is not redistributed: download it from Kaggle under the competition rules ([how](warehouse/data/README.md)).
