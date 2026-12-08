# apps/portal

Backend and (later) UI of the portal. Design: root docs/design.md section 12. Rules: [AGENTS.md](AGENTS.md).

## What exists now
- `ask_ai.py`: the optional **Ask AI** module (docs/design.md section 11). A Claude API tool-use loop whose tools are the
  `fdp_mcp` tool functions, called directly. Certified-only (`require_certified` is never exposed), at most 8 steps and
  300 rows per tool result, no streaming, prompt caching on system prompt and tools.
  - `is_configured()` is true only when `ANTHROPIC_API_KEY` is set; `ask_status()` returns
    `{configured, model, daily_limit, used_today}` for the portal to hide the tab.
  - `ask(question, client=None, user_scope=None)` returns `{answer, tools_called, steps, usage, ...}` or raises
    `AskNotConfigured` / `AskLimitReached`. The `anthropic` package is imported lazily (`uv sync --extra ask`).
  - Settings: `FDP_ASK_MODEL` (default `claude-sonnet-5-5`), `FDP_ASK_DAILY_LIMIT` (default 50, counted per UTC date in
    `var/ask_counter.json`). One JSONL line per question in `var/ask_log.jsonl` (question, answer, tools with arguments,
    tokens, steps, latency; full customer ids are shortened; no secrets).
  - Tests use a fake client: `tests/unit/test_ask_ai.py`.
- **The backend API** (`main.py`, `common.py`, `routers/`): FastAPI, 24 endpoints under `/api/...`, the static front end
  from `static/` at `/` (mounted last; `/` returns `index.html` when present). No login, CORS off, read-only warehouse.
  Routers are thin: they call the `fdp_mcp` tool functions (certified only) and use fixed read-only SQL only where no tool
  exists (cohort, lifecycle, top articles, sample customers, customer-prefix lookup) with identifiers in code and values bound.
  The full contract, with an example response per endpoint, is [API.md](API.md).
  - Envelope `{"data", "meta": {data_through, as_of_date, target, synthetic, caveats}}`; errors
    `{"error": {code, message, hint}}` (400 invalid input or tool refusal, 403 review disabled, 404 unknown, 429 Ask AI limit,
    503 warehouse or index missing with a how-to-fix hint).
  - Customer ids never leave the server in full: 8-character prefixes in and out, every response scrubbed of 64-hex strings.
  - Request log: method, route template, status, milliseconds (no query strings, no ids).
- `events.yml`: optional user-provided Trends annotations, empty by default (shown as "annotation, not from the data").
- `static/`: design tokens, and the front end built by the UI agent.

## Endpoints
| Endpoint | Source |
|---|---|
| `GET /api/status` | registry, `ask_status`, tool list |
| `GET /api/overview` | `query_metrics` (last complete week vs previous, 26-week series), `list_alerts` |
| `GET /api/metrics` | `list_metrics` (certified, with trend grains and dimensions) |
| `GET /api/trends` | `get_trend` (+ `events.yml`) |
| `GET /api/customers/segments` | `query_metrics` breakdowns, customer domain |
| `GET /api/customers/cohort` | fixed SQL on `gold.mart_customer_cohort` |
| `GET /api/products/concentration` | `query_metrics`, product domain |
| `GET /api/products/lifecycle` | fixed SQL on `gold.mart_product_lifecycle` |
| `GET /api/products/top` | fixed SQL on `gold.fact_sales_line` + `gold.dim_article` |
| `GET /api/products/search`, `GET /api/products/similar/{article_id}` | `search_articles`, `similar_articles` |
| `GET /api/reco/overview` | `query_metrics` (reco), `list_alerts` (A10) |
| `GET /api/reco/customers`, `GET /api/reco/customer/{prefix}` | fixed SQL (md5 order); `get_customer_profile` + `recommend_for_customer` |
| `GET /api/platform` | dbt manifest and run results, `scripts/check_definitions.py`, data manifest, tools, evals, `var/rag/meta.json` |
| `GET /api/catalog`, `GET /api/catalog/lineage/{domain}/{metric}` | semantic registry, dbt manifest |
| `GET /api/questions/trees`, `GET /api/questions/run` | registry trees, `analyze_rca` |
| `GET /api/reports`, `GET /api/reports/{name}`, `POST /api/reports/{name}/review` | `fdp_mcp.reports` (review is a human action) |
| `GET /api/alerts` | `list_alerts` |
| `POST /api/ask` | `ask_ai.ask` (404 unless configured) |

## Run
```bash
uv run uvicorn apps.portal.main:app --reload       # http://127.0.0.1:8000  (API docs: /api/docs)
uv run pytest tests/unit -q -k portal              # no warehouse needed
uv run pytest tests/integration -q -m integration -k portal   # sample warehouse, read-only
```
Do not run `dbt build` or `reco` while the portal holds the DuckDB file (one writer).

## Environment variables (`FDP_PORTAL_*`; warehouse settings come from `fdp_mcp.env`)
| Variable | Default | Meaning |
|---|---|---|
| `FDP_PORTAL_ALLOW_REVIEW` | off | `1` enables `POST /api/reports/{name}/review` (a human action; the control is a tripwire, see API.md) |
| `FDP_PORTAL_STATIC_DIR` | `apps/portal/static` | folder served at `/` |
| `FDP_PORTAL_EVENTS_FILE` | `apps/portal/events.yml` | trend annotations |
| `FDP_PORTAL_LOG_LEVEL` | `INFO` | request-log level |
Also used: `FDP_TARGET`, `FDP_DUCKDB_PATH`, `FDP_REPORTS_DIR`, `FDP_RAG_DIR`, `FDP_ASK_MODEL`, `FDP_ASK_DAILY_LIMIT`, `ANTHROPIC_API_KEY`.

## Tests
`tests/unit/test_portal_api.py` (every router function, fake context and monkeypatched tools),
`tests/unit/test_portal_api_doc.py` (API.md and the routes agree, examples are aggregates only),
`tests/integration/test_portal_api.py` (sample warehouse: envelopes, no 64-hex id in any response, injection refused,
each endpoint under 2 s).

## Not yet
Tabs are built by the UI agent (`static/`); the Analysis-lab ideas of docs/design.md 12.1 are backlog.

## Portal tour

The left menu has three groups. Screenshots come from the UI tests on the **synthetic sample**: they show how the
pages work, not facts about H&M. The Ask AI page appears only when a language-model API key is configured.
Design choices: [`docs/design/redesign-plan.md`](../../docs/design/redesign-plan.md); one brief per page in
[`docs/design/pages/`](../../docs/design/pages/).

### Dashboard
Read the numbers.

#### Overview
The last complete week against the week before, in one sentence, four tiles and a 26-week line. ([brief](../../docs/design/pages/overview.md))

![Overview](../../docs/images/portal/overview.png)

#### Trends
Any certified metric by day, week or month, optionally split by one dimension. ([brief](../../docs/design/pages/trends.md))

![Trends](../../docs/images/portal/trends.png)

#### Customers
Segments by age, club status, news frequency and channel, and the cohort retention heatmap. ([brief](../../docs/design/pages/customers.md))

![Customers](../../docs/images/portal/customers.png)

#### Products
Concentration of sales, lifecycle curves, top articles and product search. ([brief](../../docs/design/pages/products.md))

![Products](../../docs/images/portal/products.png)

### Ask & actions
Find out why, and decide what to do.

#### Recommendations
Offline MAP@12 by model and segment, and 12 suggestions with reasons for a sample customer. ([brief](../../docs/design/pages/recommendations.md))

![Recommendations](../../docs/images/portal/recommendations.png)

#### Question board
Why a number changed: the exact split of the change and the segments that drove it. ([brief](../../docs/design/pages/question-board.md))

![Question board](../../docs/images/portal/question-board.png)

#### Review desk
Reports from the analysis workflows; every number links to the query that produced it. ([brief](../../docs/design/pages/review-desk.md))

![Review desk](../../docs/images/portal/review-desk.png)

#### Alerts
Rules replayed as of any date; each alert names the segments and ends with one action. ([brief](../../docs/design/pages/alerts.md))

![Alerts](../../docs/images/portal/alerts.png)

### Data architecture
See where each number comes from.

#### Semantic catalog
Metrics, formulas, business rules, glossary and column lineage. ([brief](../../docs/design/pages/semantic-catalog.md))

![Semantic catalog](../../docs/images/portal/semantic-catalog.png)

#### Platform
Model lineage, data-check results, definition coverage and the data manifest. ([brief](../../docs/design/pages/platform.md))

![Platform](../../docs/images/portal/platform.png)

### On a phone
Under 640 px the menu becomes a single select at the top.

![Overview on a phone](../../docs/images/portal/overview-mobile.png)
