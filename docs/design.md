# Design

> Working design document and the source of truth for how the platform is built. Run instructions are in the
> [README](../README.md); progress is in [status.md](status.md); history is in [decisions.md](decisions.md).

An end-to-end **Data & AI platform** for fashion e-commerce analytics. It runs on the public
**H&M Personalized Fashion Recommendations** dataset (Kaggle), about 31M transactions, and costs $0 to run.

Its architecture is a medallion dbt warehouse, then a governed semantic layer, then an MCP server, then an agent and portal. On top of that it adds root-cause analysis (RCA), anomaly alerts, retrieval over business and product context (RAG), personalised recommendations, measurable agent evals, and CI.

It is also built **with** agents and **for** agents:
- column-level data definitions plus a semantic layer that links every metric to the columns it uses;
- business question trees and packaged analysis workflows (skills);
- a human review desk before any analysis is published;
- an agent-ready repository (`AGENTS.md`, skills, specialised subagents, hooks);
- a build-and-test log that every task appends to.

---

## Contents
1. [Problem statement](#1-problem-statement)
2. [Data source](#2-data-source)
3. [Architecture](#3-architecture)
4. [Tech stack](#4-tech-stack)
5. [Repository layout](#5-repository-layout)
6. [Domains & metrics](#6-domains--metrics)
7. [Semantics: data definitions + semantic layer](#7-semantics-data-definitions--semantic-layer)
8. [MCP tools](#8-mcp-tools)
9. [Alerts](#9-alerts)
10. [Recommendations (the provider's question)](#10-recommendations-the-providers-question)
11. [Ask AI (optional) & RAG](#11-ask-ai-optional--rag)
12. [Portal](#12-portal)
13. [Agentic analytics design](#13-agentic-analytics-design)
14. [Building with agents (agent-ready repository)](#14-building-with-agents-agent-ready-repository)
15. [Build & test log](#15-build--test-log)
16. [Roadmap](#16-roadmap)
17. [Decision log](#17-decision-log)
18. [Open questions & brainstorm](#18-open-questions--brainstorm)
19. [Design patterns used](#19-design-patterns-used)
20. [Verification plan](#20-verification-plan)
21. [References](#21-references)

---

## 1. Problem statement

H&M sells fashion through physical stores and online, to about 1.4M customers and across about 105k articles. Two years of history (2018-09 → 2020-09) include the **COVID-19 store closures of spring 2020**, which makes the "why did it move?" questions unusually interesting.

### The provider's question (Kaggle competition)
> **Which articles will each customer buy in the next 7 days?**
> Predict 12 articles per customer. Scored with MAP@12.

### The business questions this platform answers
| # | Question type | Examples |
|---|---|---|
| 1 | **What happened?** | Sales, units, active customers, and average item price by week, by index group (Ladieswear, Menswear, Divided, Baby/Children, Sport), and by channel |
| 2 | **Why did it move?** | In spring 2020, did sales fall because fewer customers bought, because they bought less often, or because baskets got smaller? How much moved from stores to online? Which garment groups drove the change? |
| 3 | **Who are our customers?** | New vs returning customers, repeat rate, cohort retention; club members vs non-members; age bands; customers who use one channel vs both |
| 4 | **What sells, and for how long?** | Product lifecycle (sales in the weeks after launch), long-tail concentration (share of sales from the top 1% of articles), colour and seasonal trends |
| 5 | **What will each customer buy next?** | The provider's question: personalised recommendations and "similar articles" |
| 6 | **What does it mean, and what should we do?** | Metric definitions, caveats, playbooks such as "online share jumped: what to check" |

**Goal:** one governed metric layer that people (portal), AI agents (MCP and chat) and reports all query, so every answer uses the same numbers. Accuracy is measured with golden-question evals, and recommendation quality with MAP@12.

### KPI tree (v1)
```
Sales            = Active customers × Visits per customer × Items per visit × Avg item price
Visit            = one customer on one day in one channel   (the data has no basket or receipt id)
Online share     = Online sales / Sales
```

---

## 2. Data source

### H&M Personalized Fashion Recommendations (Kaggle competition, 2022)
| File | Rows (approx.) | Content |
|---|---|---|
| `transactions_train.csv` | ~31.8M | `t_dat`, `customer_id`, `article_id`, `price`, `sales_channel_id`. Dates 2018-09-20 → 2020-09-22. |
| `customers.csv` | ~1.37M | `customer_id`, `FN`, `Active`, `club_member_status`, `fashion_news_frequency`, `age`, `postal_code` (hashed) |
| `articles.csv` | ~105k | Product hierarchy (`product_type`, `product_group`, `department`, `index`, `index_group`, `section`, `garment_group`), colour attributes, `detail_desc` (free-text description) |

**Quirks to handle; confirm all of them on the real data** (so far only the synthetic sample was profiled, and it was built to have these quirks, so it cannot confirm them):
- **`price` is scaled.** It is not real currency, so report it as a "price index", never as € or $.
- **`sales_channel_id` has only two values, `1` and `2`**, and isn't officially documented. The common community reading is 1 = store and 2 = online. Phase 0 confirms it with the check below: store sales should collapse during the spring 2020 closures, and online sales should not.
  ```sql
  SELECT date_trunc('week', t_dat) AS wk, sales_channel_id, count(*) AS lines, sum(price) AS sales
  FROM read_parquet('warehouse/data/raw/hm/transactions.parquet')
  WHERE t_dat BETWEEN '2020-02-01' AND '2020-06-30'
  GROUP BY ALL ORDER BY wk, sales_channel_id;
  ```
  The confirmed mapping goes into the seed `warehouse/dbt/seeds/ref/ref_sales_channel.csv` (`1,Store` / `2,Online`, or the reverse).
- **`article_id` has a leading zero.** Store it as text, never as an integer.
- **No basket, receipt, session or web-event data.** A "visit" is approximated as customer × day × channel.
- **Identical rows repeat.** Buying two of the same article in one visit shows up as two identical rows, so rows must **not** be deduplicated.

### Getting the data: download, never redistribute
- The data comes under the Kaggle competition rules, so the repo **does not ship it**.
- `scripts/fetch_data.py`:
  1. Downloads **only the three CSV files** with the Kaggle API (`kaggle competitions download -f <file>`), never the image folder. You need a free Kaggle account, the competition rules accepted, and **one** auth method: `kaggle auth login` (OAuth, kaggle >= 2), the `KAGGLE_API_TOKEN` environment variable, `~/.kaggle/access_token`, or the legacy `~/.kaggle/kaggle.json` (decision N8, 2026-12-07; the script only imports `KaggleApi` because `import kaggle` authenticates and prints a long error without credentials).
  2. Checks the SHA-256 hashes of the **source CSVs** against the committed `warehouse/data/snapshot.json` (`--verify`; the file does not exist yet, it is written by the first real download).
  3. Converts the CSVs to Parquet in `warehouse/data/raw/hm/` (gitignored). `article_id` is kept as a string.
- `warehouse/data/snapshot.json` (committed) holds per-file hashes, row counts, and the date range.
  - Hashes are taken on the CSVs, because Parquet output isn't byte-identical across library versions.

### Synthetic sample for CI and tests
- `scripts/make_sample.py` generates a **small, fully synthetic dataset with H&M's shape**: the same columns, about 5k customers, about 2k articles, about 200k transactions, and a built-in "store closure" pattern.
- It is committed under `warehouse/data/sample/`. Because it is synthetic, sharing it is allowed.
- CI and unit or integration tests run on the sample, so anyone can clone the repo and run the demo without a Kaggle account. The full dataset is for local work and the real demo.

### Frozen clock
- The data ends on 2020-09-22, so `as_of_date` defaults to **2020-09-22** (a dbt variable).
- Every relative period (last week, MTD, LTD) and every `data_through` value is computed from it.
- Golden answers never change, so eval scores stay comparable over time.

### Where the data is stored
All data lives **on the local disk, inside the project folder**: no cloud, no database server, no Docker. Git holds only code, config, docs, `snapshot.json` and the synthetic sample. Everything else is gitignored and can be rebuilt with scripts.

```
Kaggle ──fetch_data.py──► warehouse/data/landing/hm/*.csv ──convert──► warehouse/data/raw/hm/*.parquet
                                                                  │ (bronze = DuckDB views, no copy)
                                                        dbt build ▼
                                          warehouse/db/fdp.duckdb  [silver, gold; schema reco written by reco/]
                                                                  │
                          rag/build_index.py ──► var/rag/*.parquet │ read-only
                                                                  ▼
                                 MCP server · agent · portal ──► var/ (alerts, logs, evals)
```

| Layer | Location | Format | Contents | In Git? | Est. size* |
|---|---|---|---|---|---|
| Landing | `warehouse/data/landing/hm/` | CSV | Exact Kaggle download of the three structured files: `transactions_train.csv`, `customers.csv`, `articles.csv`. **No images.** | ✗ | ~3.5 GB |
| Manifest | `warehouse/data/snapshot.json` | JSON | SHA-256 of each CSV, row counts, date range | ✓ | < 10 KB |
| Bronze | `warehouse/data/raw/hm/` | Parquet (zstd) | Same rows and columns as the CSVs, types fixed (`article_id` as text, `t_dat` as date). dbt reads these as **views**, so the data isn't copied. | ✗ | ~0.5–1 GB |
| Sample | `warehouse/data/sample/` | Parquet | Synthetic H&M-shaped data for CI and demos without an account | ✓ | a few MB |
| Silver + Gold + reco | `warehouse/db/fdp.duckdb` (full), `warehouse/db/fdp_sample.duckdb` (sample) | DuckDB file | Schemas `silver` (cleaned 1:1 tables), `gold` (dims, facts, `mart_<domain>_*`) and `reco` (`reco_predictions`, `reco_eval`, `reco_runs`, written by `reco/`, outside dbt's schemas) | ✗ | ~3.5-4 GB (extrapolated) |
| Seeds | `warehouse/dbt/seeds/ref/` | CSV | Small reference lists: age bands, channel names, index-group order | ✓ | KB |
| dbt artifacts | `warehouse/dbt/target/` | JSON | `manifest.json` and `run_results.json`, read by the portal's Platform tab and alert A2 | ✗ | MB |
| RAG indexes | `var/rag/business.parquet`, `var/rag/products.parquet` | Parquet | Text chunks + embeddings (products: ~105k × 384 float32) | ✗ | ~200 MB |
| Runtime | `var/alerts/`, `var/ask_log.jsonl`, `var/evals/` | JSON / JSONL | Alert snapshots, agent traces, eval reports | ✗ | MB |

\* Estimates, **not measured on the real data**. The silver + gold figure is an extrapolation (about 16x) from a synthetic scale build of 2M lines / 100k customers
(PASS=287, 56 s, 241 MB): **about 15-25 minutes and 3.5-4 GB** for the 31.8M real lines (decisions N15/N44/N45; the first estimate of ~1-3 GB, then ~4-6 min, was too low).
On a 16 GB machine set `FDP_DUCKDB_MEMORY_LIMIT=10GB`, use 2-4 threads and keep at least 20 GB free for temporary spill files. With a 1 GB limit
`mart_sales_metrics_period` ran out of memory; `assert_br09_lapsed_window` is the slowest test and scales worse than linearly. Landing and bronze sizes are
estimates too. Update this table after the first real build.

**Rules**
- **Keep landing CSVs** after conversion: they are the source of truth for the hashes in `snapshot.json`. They can be deleted to save space and downloaded again later.
- **Rebuild, don't back up.** `warehouse/`, `var/` and `warehouse/data/raw/` are fully reproducible from the landing CSVs with `fetch_data.py` → `dbt build` → `rag/build_index.py`.
- **Read-only serving.** The MCP server, agent and portal open `fdp.duckdb` read-only. Only `dbt build` and `reco/` write to it (`reco/` writes schema `reco`, which `dbt build` never drops).
- **What leaves the machine:** only when Ask AI is used. The agent then sends tool results (aggregates, or at most 300 rows) to the Claude API. Raw files are never uploaded.
- Disk needed: about 10 GB for the data and the warehouse, and at least 20 GB free during `dbt build` (temporary spill files; `temp_directory` is set under `config_options` in `warehouse/dbt/profiles.yml`).

---

## 3. Architecture

```
Kaggle API ─► warehouse/data/raw/hm/*.parquet     (full data, local only)
              warehouse/data/sample/*.parquet     (synthetic, committed, used in CI)
        │  dbt-duckdb (sources = external Parquet views, "bronze"; the target picks full or sample)
        ▼
warehouse/db/fdp[_sample].duckdb
  silver   one source table → one typed table (article_id as text, age bands, channel names)
  gold     dim_customer, dim_article, dim_date, fact_sales_line, fact_visit, mart_<domain>_*
  reco     reco_predictions, reco_eval, reco_runs   (written by reco/; dbt reads them as sources)
        ▼
semantic/<domain>/metrics.yml       custom YAML semantic layer
        ▼
fdp_mcp  (MCP server, stdio, read-only DuckDB)  ◄── rag/ search indexes (business context, product catalogue)
   ├──► Claude Desktop / Claude Code
   ├──► apps/portal  (FastAPI + vanilla JS)
   └──► apps/portal/ask_ai.py  (optional, only with an API key)
reco/  baseline recommenders ──► reco.reco_* ──► MAP@12 on the last week
```

Model-level lineage: [warehouse/lineage.md](../warehouse/lineage.md).

**Orchestration (optional):** `warehouse/orchestration/airflow/dags/fdp_build_pipeline.py` runs the same CLI commands in order (ingest → transform → semantic → ml → search → quality), manual trigger only. See `warehouse/orchestration/airflow/README.md`.

**Rules that make the design work**
- **Clients never send SQL.** The server builds SQL only from identifiers validated against the YAML, plus bound parameters.
- **The server is domain-agnostic.** Adding a domain means adding marts, a YAML file, evals and docs. No server code changes. (Phase 4 showed the limit: the RCA tool had to be made domain-aware so that it never uses a dimension a domain lacks, decision 2026-12-07.) The `reco` domain is the one expected exception to the four-mart contract (see §7.4).
- **DuckDB locking.** Many processes can read at once, but `dbt build` needs the write lock. Build first, then serve.

---

## 4. Tech stack

| Layer | Choice | Cost |
|---|---|---|
| Storage / compute | DuckDB + Parquet. 31M rows is comfortable on a laptop; 16 GB RAM recommended | $0 |
| Transformation | dbt-core + dbt-duckdb (targets `full` and `sample`) | $0 |
| Semantic layer | Custom YAML (`semantic/<domain>/metrics.yml`) | $0 |
| Serving to agents | MCP Python SDK (FastMCP), stdio | $0 |
| Ask AI (optional) | Claude API (Anthropic SDK), default `claude-sonnet-5-5`; used only if `ANTHROPIC_API_KEY` is set | **The only paid part**, capped by `FDP_ASK_DAILY_LIMIT` |
| RAG / product search | `fastembed` (bge-small, runs locally) + BM25 (RRF fusion); cosine search in DuckDB/NumPy | $0 |
| Recommendations | SQL / Polars baselines; LightGBM ranker in the backlog | $0 |
| Portal | FastAPI + vanilla JS | $0 |
| CI | GitHub Actions on free runners, using the synthetic sample | $0 |
| Orchestration (optional) | Apache Airflow 3 in **WSL2** (no Docker), manual trigger, one DAG `fdp_build_pipeline` | $0 |
| Python tooling | uv, `pyproject.toml`, ruff, pytest, pre-commit (gitleaks) | $0 |

Without `ANTHROPIC_API_KEY`, everything still works: the **Ask AI tab is hidden** and its evals are skipped. The MCP server, analysis skills (through Claude Desktop/Code), RAG search and every other tab work without it.

---

## 5. Repository layout

```
fashion-data-ai-platform/
├── warehouse/            everything that produces the data
│   ├── data/             sample/ (synthetic, committed); raw/ and landing/ (real data, git-ignored)
│   ├── dbt/              silver, gold, marts, seeds, tests, data definitions
│   ├── orchestration/    optional Airflow DAG (WSL2, no Docker)
│   ├── db/               built DuckDB files (git-ignored)
│   └── lineage.md        generated model lineage and catalogue
├── semantic/             metrics, glossary, business rules, question trees
├── mcp_server/           fdp_mcp: tools, RCA, alerts, report checker
├── reco/                 recommendation baselines and MAP@12 evaluation
├── rag/                  search indexes and retriever
├── apps/portal/          FastAPI API and vanilla JS pages
├── evals/                golden questions, skill golden runs, Ask AI question set
├── tests/                unit/, integration/, ui/, orchestration/
├── scripts/              data download, sample generator, checks, lineage, resume test
├── docs/                 design, status, decisions, domains, playbooks, reports (draft → reviewed → published)
├── agentic/, .claude/    how AI agents are set up: plans, skills, subagents, warn-only hooks (§14)
├── logs/                 build and test log (local, not published)
└── .github/workflows/    ci.yml, evals.yml (manual)
```

`var/` (indexes, alert snapshots, logs) and `warehouse/db/` are created locally and never committed.

---

## 6. Domains & metrics

| Domain | State | Built from | Metrics (as built) | Dimensions |
|---|---|---|---|---|
| `sales` | **built**, 13 metrics certified | transactions, articles, customers | `sales` (price index), `units`, `lines` (daily only), `visits`, `active_customers`, `online_sales`, `store_sales`, and ratios `avg_item_price`, `items_per_visit`, `visits_per_customer`, `sales_per_customer`, `online_share`, `store_share` | index_group, product_group, garment_group, department, colour_group, sales_channel, age_band, club_member_status |
| `customer` | **built**, 14 metrics certified | transactions, customers | `active_customers`, `new_customers`, `new_customers_unreported`, `returning_customers`, `repeat_customers`, `active_customers_90d`, `lapsed_customers`, `omnichannel_customers`, `store_only_customers`, `online_only_customers`; ratios `repeat_rate`, `new_share`, `returning_share`, `omnichannel_share`; extra table `mart_customer_cohort` (retention computed at query time) | age_band, club_member_status, fashion_news_frequency, preferred_channel |
| `product` | **built**, 8 metrics certified | transactions, articles | `articles_sold`, `new_articles`, `sales`, `units`, `top1pct_sales`, `top1pct_articles`; ratios `top1pct_concentration`, `avg_sales_per_article`; extra table `mart_product_lifecycle` | index_group, product_type, garment_group, colour_group, department |
| `reco` (ML) | **built**, 6 metrics certified on the synthetic sample only; **three marts, not four** (no daily grain exists for an evaluation run; see the reco section of [`warehouse/dbt/README.md`](../warehouse/dbt/README.md)) | `reco.reco_*` tables (Python engine, outside dbt) | `map_at_12`, `recall_at_12`, `coverage`, `repurchase_share`, `customers_evaluated`, `lift_vs_popularity_map` (all non-additive, stored per run) | model (always present), customer segment (age band, activity level, customer type) |

The metric lists above are what `semantic/<domain>/metrics.yml` holds today (the list was *not* frozen in Phase 0: profiling needed real data, and the sales
domain grew from 8 to 13 metrics while it was built). Not built from the first idea: `cohort_retention_w4/w12` and `sales_first_n_weeks` are served by the two extra tables instead of metrics.
Per-domain definitions, rules used, reconciliation and change logs: [`docs/domains/`](domains/sales.md).

---

## 7. Semantics: data definitions + semantic layer

Semantics has **two parts with different jobs**:

| Part | Answers | Lives in | Covers |
|---|---|---|---|
| **Data definitions** (data dictionary) | "What *is* this column?" | `warehouse/dbt/models/silver/hm/_hm__models.yml` (and the gold dims/facts YAML) | Every table and column in silver: meaning, type, unit, allowed values, grain, source column, caveats |
| **Semantic layer** | "How is this business number *calculated*, and from which columns?" | `semantic/<domain>/metrics.yml`, `semantic/glossary.yml` | Metrics, formulas, dimensions, which silver columns each metric depends on, additivity, domain, owner, status |

A third, smaller file completes the **business notebook**: `semantic/business_rules.yml` (§7.6). It holds the company-specific choices an agent can't guess, e.g. "is an *active* customer counted over 30 or 90 days?"

Agents read all three **through tools** (`describe_table`, `describe_column`, `list_metrics`, `explain_metric`, `get_business_rules`, `search_knowledge`); none is pasted into prompts.

### 7.1 Data definitions (silver data dictionary)
One YAML block per silver model, next to the SQL. Every column has a `description`, a `data_type` and a `meta` block:

```yaml
models:
  - name: transactions
    description: One row per unit sold. Identical rows = several units of the same article in one visit; never deduplicate.
    meta: {grain: one row per unit sold, source_file: transactions_train.csv, owner: data}
    columns:
      - name: t_dat
        data_type: date
        description: Purchase date (day only, no time of day).
        meta: {business_name: Purchase date, source_column: t_dat}
        tests: [not_null]
      - name: price
        data_type: double
        description: Scaled price of one unit. Not real currency.
        meta: {business_name: Price index, unit: price index, caveat: compare relative changes only, source_column: price}
        tests: [not_null]
      - name: sales_channel
        data_type: varchar
        description: Store or Online, mapped from sales_channel_id through the seed ref_sales_channel.
        meta: {business_name: Sales channel, allowed_values: [Store, Online], source_column: sales_channel_id}
        tests: [{accepted_values: {values: [Store, Online]}}]
      - name: customer_id
        data_type: varchar
        description: Customer key, a 64-character hash from the source.
        meta: {business_name: Customer, pii: pseudonymised, source_column: customer_id}
```

**Rules**
- **Coverage = 100%.** `scripts/check_definitions.py` reads `warehouse/dbt/target/manifest.json` and fails CI if any silver column, or gold dim/fact column, lacks a `description` or `meta.business_name`.
- **Generated outputs:** `docs/data-dictionary.md` (by `build_data_dictionary.py`), one RAG chunk per column, and the MCP tools `describe_table` / `describe_column`.
- **Tests sit next to definitions:** a definition that says "allowed values: Store, Online" also has the matching dbt test.

### 7.2 Semantic layer (metrics, formulas, lineage)
The format has four core keys (`tables`, `dimensions`, `period_base`, `period_ratio`) plus the keys listed below. What the files really use today
(validated by `fdp_mcp` `validate_spec`):

| Level | Keys |
|---|---|
| File | `domain`, `tables` (`period`, `daily`, `periods`, `status`), `period_notes` (how to query the period mart; shown to agents), optional `extra_tables` (e.g. cohort, lifecycle: documented, not metric tables), `dimensions`, `metrics` |
| Dimension | `column` (the mart column; **equals the dimension id**, e.g. `index_group`, not `index_group_name`), `label`, `total_value` (`"(All)"`), `synonyms`, `values`, `depends_on` (the silver column), `in_daily_mart` (false = only the period mart has it), `description` |
| Metric | `kind` (`period_base` / `period_ratio`), `column`, `daily_column`, `daily_only` (true = the column exists only in the daily mart, e.g. `lines`), `numerator` / `denominator` (ratios), `percent` (true = a fraction shown x 100), `label`, `unit`, `formula`, `depends_on`, `additivity`, `additive_across`, `grain`, `owner`, `status`, `description` |

`additive_across: [dimension ids]` says across which dimensions a `non_additive` metric may still be summed. Example: a customer has one `age_band`, so
`active_customers` adds up across the values of `age_band`, but never across weeks. Without the key a non-additive metric is never summed.
`status` moves **draft → certified** only after every golden question that names the metric passes (marked in the file with a comment
`# certified <date> by golden questions <ids>`); the semantic-steward edits the file, the QA agent proposes the flip (§14.4).

```yaml
domain: sales
tables:
  period:  gold.mart_sales_metrics_period
  daily:   gold.mart_sales_metrics_daily
  periods: gold.mart_sales_period
  status:  gold.mart_sales_data_status
period_notes: |
  How to query the period mart: filter on the `breakdown` column ('(All)' = the one total row; '<dimension id>' = one row per value of that dimension) ...
dimensions:
  index_group:
    column: index_group              # mart column = dimension id
    label: Index group
    total_value: "(All)"
    values: ["Ladieswear", "Divided", "Menswear", "Sport", "Baby/Children"]
    depends_on: [silver.articles.index_group_name]
    in_daily_mart: true
    description: Top of the assortment hierarchy.
metrics:
  sales:
    kind: period_base
    column: sales
    daily_column: sales
    label: Sales (price index)
    unit: price index
    formula: SUM(transactions.price)
    depends_on: [silver.transactions.price, silver.transactions.t_dat]
    additivity: additive            # additive | non_additive | ratio
    grain: [day, sales_channel, index_group, garment_group, age_band, club_member_status]
    owner: analytics
    status: certified               # draft | certified | deprecated
    description: Gross sales, sum of the scaled price. Not real currency; compare relative changes only (BR01).
  active_customers:
    kind: period_base
    column: active_customers
    label: Active customers
    formula: COUNT(DISTINCT transactions.customer_id)
    depends_on: [silver.transactions.customer_id, silver.transactions.t_dat]
    additivity: non_additive
    status: certified
    description: Distinct customers with at least one purchase in the period. Cannot be summed across periods or segments.
  online_share:
    kind: period_ratio
    numerator: online_sales
    denominator: sales
    percent: true
    formula: online_sales / sales
    additivity: ratio
    label: Online share of sales
    status: certified
```

`semantic/glossary.yml` defines business terms used across domains, e.g. *visit* (customer × day × channel), *active customer*, *new customer*, *online share*. Each term links to the metrics that use it.

### 7.3 How the two parts are checked together
`python -m fdp_mcp.server --check` (and CI) fails if:
1. a metric's or dimension's `depends_on` names a column that has no data definition;
2. a metric's `column` is missing from its domain's marts (`validate_db`);
3. a `non_additive` metric is exposed to summing tools such as `query_daily`;
4. a question tree (§7.5) uses an unknown metric or dimension.

Two more rules:
- **The agent uses only `certified` metrics by default** (`FDP_REQUIRE_CERTIFIED=true`; the override is Python-only, used by the golden-question runner, and is not exposed to MCP clients). A `draft` metric, when allowed, is labelled as draft in the answer.
- **Changing a definition or formula needs a change-log entry** in `docs/domains/<d>.md` (sales, customer, product exist), as the breaking-change policy in `docs/conventions.md` requires.

The portal's Semantic catalog shows the full lineage: **metric → mart column → gold model → silver column → source CSV column**.

### 7.4 Mart contract (four marts per domain)
| Mart | Grain / rules |
|---|---|
| `mart_<d>_period` | The period catalogue: `period_type` (ltd/week/month; weeks are **ISO**, Monday start), `period_label`, `period_sort`, `period_start`, `period_end`, `is_partial`, `data_through`. `is_partial` is also true when a period starts before the data starts (2018-W38, 2018-09) |
| `mart_<d>_metrics_period` | One row per period x **grid row**. A `breakdown` column names the grid: `'(All)'` is the **one total row** per period (every dimension column is `'(All)'`); `'<dimension id>'` holds one row per value of that single dimension (the other dimension columns are `'(All)'`). The period catalogue is **left-joined**, so every period has a total row, even one with no sales. The total row is computed from the base lines, **never the sum of the other rows** (distinct counts) |
| `mart_<d>_metrics_daily` | Additive values by day. It carries **several dimensions together** (sales: `sales_channel`, `index_group`, `garment_group`, `age_band`, `club_member_status`; customer: its four dimensions, no channel; product: `index_group`, `product_type`), no `'(All)'` rows, and only some dimensions: those with `in_daily_mart: false` in the YAML are period-mart only. Combinations of dimensions come from here |
| `mart_<d>_data_status` | One row per source table: `source`, `latest_at` (**`max(t_dat)` of the transactions**, i.e. true freshness, not the frozen clock), `row_count`, `as_of_date` (the frozen clock, 2020-09-22), `gold_table`, `gold_row_count`. `latest_at` <= `as_of_date` |
| Extra tables (not one of the four) | Domain-specific tables with their own contract, documented in `extra_tables` of the YAML: `mart_customer_cohort` (cohort month x months since first purchase) and `mart_product_lifecycle` (launch week x index group x weeks since launch) |

**Why a `breakdown` column** (decision 2026-12-07): the contract test `mart_has_total_row` needs one column that is `'(All)'` on exactly one row per period; with
eight dimension columns that is impossible, so the mart says which dimension a row breaks down by. Tools and agents must filter on `breakdown`, never only on the value column.

**The `reco` exception:** the recommendation domain has three marts and no daily mart (its numbers are evaluation results, not a time series).
See the reco section of [`warehouse/dbt/README.md`](../warehouse/dbt/README.md) (written by the data engineer while Phase 5 is in progress).

The contract is enforced by dbt `contract: {enforced: true}`, by the `mart_has_total_row` (on `breakdown`) and `mart_no_total_rows` tests, and by the server's start-up checks `validate_spec` and `validate_db` (`python -m fdp_mcp.server --check`).

### 7.5 Business question trees ("question board")
A question like "why did sales drop?" is only answerable once it is split into checkable branches. Analysts write those splits **once**, as YAML. `analyze_rca`, the analysis skills and the portal all follow them, so answers are reproducible.

```yaml
# semantic/question_trees/why_sales_changed.yml
id: why_sales_changed
question: Why did sales change between two periods?
root_metric: sales
decompose:                 # KPI-tree split, computed by analyze_rca
  - active_customers
  - visits_per_customer
  - items_per_visit
  - avg_item_price
branches:                  # where to look next, in this order
  - {by: sales_channel, question: Did the change come from stores or online?}
  - {by: index_group,   question: Which index group drove it?}
  - {by: garment_group, question: Which garment group within it?}
  - {by: age_band,      question: Which customer age band?}
stop_when: a branch explains at least 80% of the change, or depth reaches 3
```

- **Trees built (5 + 1 in progress):** `why_sales_changed`, `why_active_customers_changed`, `why_online_share_changed`, `why_new_customers_changed`, `why_assortment_concentration_changed`; the reco tree (`where_reco_underperforms`, a single-run segmentation, not a time comparison) is being added with the reco metrics (`why_reco_quality_changed` was the original name). `analyze_rca` picks the tree whose root metric matches and whose branch dimensions all exist in the metric's domain.
- **Lesson:** the first three trees shipped as invalid YAML (a `?}` inside an unquoted flow mapping); the MCP server found it. Every agent that writes YAML must load it back before reporting.
- **No region branch:** H&M's `postal_code` is hashed, so branches use channel, product hierarchy and customer segment instead.

### 7.6 Business rules (the business notebook)
An agent doesn't know whether "net revenue" excludes discounts, or whether "active" means 30 or 90 days. These choices are written down **once**, in `semantic/business_rules.yml`. Each rule has:
- an id, the rule itself and its value;
- why it was chosen;
- the metrics that use it, and the dbt variable or test that enforces it.

```yaml
- id: BR02
  name: Active customer window
  rule: A customer is "active" if they bought at least once in the last N days before the period end.
  value: {days: 90}
  why: Fashion purchase cycle; 30 days is too short for most customers.
  used_by: [active_customers_90d, repeat_rate]
  enforced_by: {dbt_var: active_window_days}
  status: approved        # proposed | approved
```

**Status: BR01–BR10 approved on 2026-12-07; BR11 and BR12 (added in Phase 4) approved on 2026-12-08.**

| ID | Rule | Value | Why / caveat |
|---|---|---|---|
| BR01 | Sales definition | **Gross sales in price index.** No discount or return fields exist, so "net sales" is **not available**; the agent must say so. | Data limitation |
| BR02 | Active customer window | Active in a period = ≥ 1 purchase in that period. *Rolling* active = purchase in the last **90 days**. | Fashion purchase cycle |
| BR03 | New customer | First purchase seen in the data. **Reported only from 2019-03-01 onward** (month granularity: a warm-up of **about 5.5-6 months** after the data start; `warmup_months: 6` and the start date are kept within one month of each other by a test). Earlier first purchases are counted as `new_customers_unreported`. | The data starts on 2018-09-20, so early "new" customers are mostly existing ones. A strict 6 months would mean 2019-04-01 (open question) |
| BR04 | Visit | Customer × day × channel | No basket or receipt id |
| BR05 | Channel mapping | `1` = Store, `2` = Online. **`confirmed: false`**: assumed, to confirm with the real data (the synthetic sample cannot confirm it). Results involving channel carry a caveat automatically | Undocumented in the source |
| BR06 | Week | ISO week (Monday start); incomplete weeks flagged `is_partial` | Decided 2026-12-07 |
| BR07 | Age bands | < 25, 25–34, 35–44, 45–54, 55+, Unknown (null age) | Readable segments; nulls kept visible |
| BR08 | Article launch date | First sale date in the data. Articles first seen in the first 8 weeks are excluded from lifecycle metrics. | They were probably launched before the data starts |
| BR09 | Lapsed customer | No purchase in the last **180 days** | Used for retention and churn views |
| BR10 | Repeat rate | Share of active customers with ≥ 2 visits in the period | Defined on visits, not rows |
| BR11 | Preferred channel | Store-visit share over the customer's whole history: > 0.6 store, < 0.4 online, 0.4-0.6 both | A project choice, not from the source; looks ahead of earlier periods; depends on BR05 |
| BR12 | Top-article share | The best-selling 1% of the articles sold in a period (at least one), ties by `article_id` | Descriptive only: no stock or margin data |

**How the rules are used and checked**
- Rule values reach SQL through dbt `vars`: business rules live in `dbt_project.yml` with a comment saying why. `--check` fails if a var differs from its rule's value.
- **Rule tests:** each rule's `enforced_by.test` names a singular dbt test `assert_brNN_<slug>` in `warehouse/dbt/tests/<domain>/` (BR11/BR12: `assert_customer_preferred_channel`, `assert_product_top1pct`). A rule whose test does not exist must be marked `planned`. Tests that need a long window (BR02, BR09) cover LTD, all months and the last 14 weeks only, because the joins are heavy at scale.
- `explain_metric` returns the rules a metric uses. `get_business_rules(topic?)` lists them. Each rule will also be a RAG chunk (planned).
- A rule moves from `proposed` to `approved` only through the decision log. Changing an approved rule needs a change-log entry in `docs/domains/<d>.md`.

---

## 8. MCP tools

**20 tools are designed and all 20 are implemented and tested (Phases 3-6): 0 planned.** The server (`fdp_mcp`) lists them with `--list-tools` (a test keeps this table equal to the registered tools);
details, example calls and algorithms are in [`mcp_server/README.md`](../mcp_server/README.md).

| Tool | Source | Status | Purpose |
|---|---|---|---|
| `list_metrics(domain)` | core | **implemented** | Catalog of metrics and dimensions |
| `list_periods(domain, period_type)` | core | **implemented** | Reporting periods |
| `query_metrics(...)` | core | **implemented** | Period values, total or broken down by **one** dimension (`breakdown`) |
| `query_daily(...)` | core | **implemented** | Additive metrics over any date range, several dimensions (`group_by`) |
| `get_data_status(domain)` | core | **implemented** | Data date and row counts |
| `explain_metric(metric, domain)` | core | **implemented** | Definition, formula, caveats, rules used |
| `list_alerts(as_of?, lookback_weeks?)` | core | **implemented** | Rule-based and anomaly alerts (A1, A2, A5, A8, A9, A10; see §9) with RCA causes |
| `get_breakdown(metric, period_type, period, dims[], domain)` | new | **implemented** | One period split by one dimension (period mart) or several (daily mart; additive metrics only) |
| `get_trend(metric, grain, start, end, dim?, domain)` | new | **implemented** | Time series; non-additive metrics need week or month |
| `compare_periods(metric, period_type, p1, p2, dim?, domain)` | new | **implemented** | Period-over-period change, rows ranked by contribution. **Ratio metrics** (e.g. `avg_item_price`, `online_share`): segment ratios do not add up, so rows are ranked by mix vs rate (`rate_effect` + `mix_effect` = the change of the ratio, `contribution_pct` = effect / total change); a segment present in only one period is `entering` / `leaving` (never a ratio of 0); no shares are given when the denominators are not additive |
| `analyze_rca(metric, period_type, p1, p2, tree?, dims?, domain)` | new | **implemented** | Ranked drivers, all exact: for additive metrics each segment's contribution; for ratio metrics a **mix vs rate split**; for `sales` also the KPI-tree split (customers x visits x items x price) by the logarithmic-mean (LMDI) method; then a drill-down that follows the question tree. Descriptive, never causal |
| `get_question_tree(id)` | new | **implemented** | A business question tree (§7.5), with its branches |
| `describe_table(table)` / `describe_column(table, column)` | new | **implemented** | Data definitions: meaning, type, unit, allowed values, caveats, and the metrics that use the column |
| `get_business_rules(topic?)` | new | **implemented** | Business rules (§7.6): value, reason, confirmation state |
| `search_knowledge(query, k, kind?)` | new | **implemented** | RAG over definitions, docs and playbooks; each hit has `source` and `kind`; result carries `index_status` |
| `search_articles(query, filters?, k)` | new | **implemented** | Semantic product search over `detail_desc` and attributes, with exact filters (`index_group`, `product_group`, `product_type`, `colour_group`), e.g. "black wide-leg trousers" + `index_group` Ladieswear; `index_status` in the result |
| `similar_articles(article_id, k)` | new | **implemented** | Nearest articles by text embedding of name, attributes and `detail_desc` (never the article itself); BM25 similarity if the index has no embeddings |
| `recommend_for_customer(customer_id, k=12)` | new | **implemented** | Precomputed top-12 recommendations from `reco.reco_predictions`, each with its reason (the baseline that contributed most) |
| `get_customer_profile(customer_id)` | new | **implemented** | Purchase history summary (aggregates only): categories, channels, recency, frequency |

**Rules the implemented tools enforce:** `FdpError` (every refusal) subclasses the MCP `ToolError`, otherwise mcp 2.3 hides the message from the client;
the `require_certified` override is a Python argument only and is not exposed to clients; any result involving `sales_channel`, `online_sales`,
`store_sales`, `online_share` or `store_share` carries the BR05 caveat while BR05 has `confirmed: false`; `online_share` split by `sales_channel` gets a note
because it is 0% or 100% by construction; two dimensions on a non-additive metric are refused with the alternative; `analyze_rca` is **domain-aware** (it never
uses a dimension the domain lacks). **Known gaps:** Q16 and Q22 of the problem statement are now covered by the search tools (the strict-xfail allow-list is empty). Percent fields are ×100 in `analyze_rca` and `compare_periods` but fractions in `query_metrics` (open question, §18). The `reco` domain has no daily grain, so `query_daily`, `get_trend`, `get_breakdown`, `compare_periods` and `analyze_rca` refuse it with an actionable message (periods are evaluation runs).

**MCP prompts (implemented, Phase 6):** each of the 6 `analysis-*` skills (§13.3) is served as an MCP prompt (name = skill name with `-` replaced by `_`, e.g. `analysis_why_sales_changed`; arguments are the skill's inputs plus a free-text `focus`), so Claude Desktop/Code users run the same packaged workflow. Two skills mapping to one prompt name raise an error; a malformed `SKILL.md` is skipped with a warning. Details: [`mcp_server/README.md`](../mcp_server/README.md#prompts).

`customer_id` is a 64-character hash in the source, so it's already pseudonymous. The portal shows shortened IDs.

---

## 9. Alerts

Alerts are evaluated as of `as_of_date`, so they are deterministic and give the same result in every demo. `list_alerts(as_of?, lookback_weeks=8)` scans the last
complete ISO weeks before `as_of`.

| Rule | Status | Check |
|---|---|---|
| A1 | **implemented** | Data age shown against `as_of_date` (`info` while the frozen clock is 0 days behind) |
| A2 | **implemented** | dbt test failures and warnings (from `run_results.json`; a stale file from an aborted build gives a false critical, so scale builds write to their own `--target-path`) |
| A5 | **implemented** | Week-over-week drop of 30% or more on a key metric (sales, units, visits, active customers, plus per-domain extras), e.g. the spring 2020 store sales collapse. A metric that exists in several domains is reported once (`sales` wins) |
| A8 | **implemented** | z-score anomaly of a daily total over the trailing 28 days (>= 3 standard deviations), with `analyze_rca` drivers attached as the cause. **It does not fire on a level shift**: a collapse that lasts several weeks stops being an outlier once it enters the window |
| A9 | **implemented** | Channel-mix shift: weekly online share moves more than 5 percentage points |
| A10 | **implemented** | Recommendation quality: in the latest evaluation period, the overall MAP@12 of the `blend` is strictly below that of `popularity` (severity `warning`). It carries informational evidence: segments with `lift_vs_popularity_map` below 1. Reads the latest run, so `as_of` does not change it. Not fired on the sample (blend 0.0247 vs popularity 0.0231) |

Implemented: A1, A2, A5, A8, A9, A10. A5 and A8 are de-duplicated across domains (`sales` wins). **A8 does not pad beyond the data:** days after the last data day are not scored as zero (an earlier version raised false criticals when `as_of` was later than the data). **Alerts refuse under a data scope:** with `FDP_SCOPE` / `request_scope` active, A5, A8 and A9 report `refused: data scope active` (they read totals across all segments); A1, A2 and A10 continue.

Alert shape: `{id, rule, severity, title, evidence, cause, action}`. Each rule records its own status, so one failure doesn't block the others.
On the synthetic spring 2020 (as of 2020-04-05): A5 fires on sales, units, visits and active customers, A9 fires (+21 pp, critical), A8 does not. This validates the tooling; it is not an H&M finding.

---

## 10. Recommendations (the provider's question)

**State: Phase 5 done on the synthetic sample.** Built: the engine in `reco/` (five baselines, MAP@12 and friends, evaluation and serving runs), the dbt `reco` marts (three, see [`warehouse/dbt/README.md`](../warehouse/dbt/README.md)), six certified `reco` metrics, the tools `recommend_for_customer` and `get_customer_profile`, alert A10. **Certification covers the synthetic sample only; the real-data evaluation is pending.** Details and parameters: [`reco/README.md`](../reco/README.md); domain page: [`docs/domains/reco.md`](domains/reco.md).

- **Setup:** train on data up to 2020-09-15 and validate on the last week (2020-09-16 → 2020-09-22). This mirrors the competition's 7-day horizon.
- **v1 baselines:** simple, explainable, SQL-based (set-based, no per-customer Python loops), parameters fixed a priori in `reco/config.yml`.
  1. Global popularity in the last week (`popularity`).
  2. Popularity within the customer's age band (`age_band_popularity`).
  3. **Repurchase:** the customer's own recent articles (recency-weighted). A strong signal in the real competition.
  4. **Bought together:** articles bought by the same customers within 14 days of each other.
  5. A blend of 1–4 by weighted reciprocal-rank fusion. Every recommendation records the baseline that contributed most as its reason; a customer with no history gets the age-band list.
- **Outputs: tables live in schema `reco`, not `gold.reco_*`** (outside dbt's schemas, so `dbt build` never drops them):
  - `reco.reco_predictions`: customer, rank, article, score, reason, model, as_of_date.
  - `reco.reco_eval`: model, segment, MAP@12, recall@12, coverage, repurchase share (segment types: overall, age band, activity level, customer type; never sum segment rows).
  - `reco.reco_runs`: parameters and code version of each run.
  - The `reco` domain's metrics come from `reco_eval` through `gold.mart_reco_*` (`semantic/reco/metrics.yml`, 6 certified metrics), so the agent can answer "how good are our recommendations for customers under 25?". Periods are evaluation runs; the `reco` period label includes the cutoff, `2020-09-16..2020-09-22 (cutoff 2020-09-15)`, so two runs with the same window cannot be mixed.
- **Evaluation (SYNTHETIC sample, 840 customers with a purchase in the validation week, run `eval_2020-09-15_2020-09-22`):**

  | Model | MAP@12 | recall@12 | coverage | repurchase share |
  |---|---|---|---|---|
  | popularity | 0.0231 | 0.0702 | 0.0060 | 0.2419 |
  | age_band_popularity | 0.0284 | 0.0724 | 0.0205 | 0.2453 |
  | repurchase | 0.0180 | 0.0497 | 0.7685 | 1.0000 |
  | bought_together | 0.0123 | 0.0336 | 0.5050 | 0.0935 |
  | **blend** | 0.0247 | 0.0660 | 0.7525 | 0.8929 |

  **Honest reading:** the blend barely beats global popularity (+0.0016 MAP@12) and **loses to age-band popularity**. The data is synthetic with a weak repurchase signal while
  the blend leans on repurchase, and the weights were hand-set and **not tuned** to improve this number. The roadmap bar "blend beats popularity" is met only barely and says
  nothing about real data, where repurchase is known to be a strong signal. Do not read quality into these numbers. An independent pandas cross-check on 50 customers matched the engine exactly, so this is not a bug.
- **Determinism rule:** a ranking never depends on parallel float summation order (thread count, chunk count, repeated runs). Score terms are cast to fixed-point `DECIMAL`, summed exactly, **rounded to 9 decimals before ranking**, and ties are broken by `article_id`. The Phase 4-5 review found that float `sum()`s computed in parallel made equal scores differ in the last bit, so ranks 11 and 12 could swap between runs (the first determinism test used a tiny fixture without parallelism and could not see it). Fixed; tests now serve under several thread and chunk settings and require byte-identical tables. The fix did not move the evaluation table (equal to 12 decimals); it changed 39 list positions (19 customers) in the serving table.
- **Certification:** all six metrics are certified by golden questions: `evals/reco` (42) and `evals/reco_tools` (39). 25 of them are fully independent re-derivations from silver (five models x four breakdown grids x six measures, with the co-occurrence and the reciprocal-rank blend re-implemented in SQL); the rest are labelled CONSISTENCY. Real data has not been run.
- **Backlog:** a LightGBM ranker over candidate features.

---

## 11. Ask AI (optional) & RAG

> **Status (Phase 6, on the synthetic sample): RAG is built and tested. Ask AI is built but has only ever been tested with a fake client: it has never talked to the real Anthropic API** (no `ANTHROPIC_API_KEY` was available), so its behaviour with the real model is unverified and its eval is skipped. Details: [`rag/README.md`](../rag/README.md), [`apps/portal/README.md`](../apps/portal/README.md).

**Ask AI: a simple, optional Q&A (`apps/portal/ask_ai.py`)**
- **One module, no separate agent package.** The MCP tool functions are passed to the Claude API as tools (wrappers that hide Python-only arguments such as `require_certified`), and the loop runs until Claude answers.
- **Only when an API key exists.** If `ANTHROPIC_API_KEY` is not set (or the `anthropic` package is missing), the Ask AI tab is **hidden** and `/api/ask` returns "not configured". Nothing else depends on it. The `anthropic` package is an optional extra (`uv sync --extra ask`).
- **Plain request/response:** no streaming. The answer comes back with the list of tools called.
- **Limits:**
  - `MAX_STEPS=8` and `MAX_ROWS=300` per tool result (oversized results are shortened and flagged);
  - `FDP_ASK_DAILY_LIMIT` (default 50 questions per UTC day) caps API cost;
  - model set with `FDP_ASK_MODEL`.
- **Log:** one line per question in `var/ask_log.jsonl`: question, answer, tools with arguments, tokens; full customer ids are shortened.
- **Rules in the system prompt:**
  - answer only from tool results;
  - cite the period and `data_through`;
  - say "price index", never currency;
  - follow the business rules;
  - never sum breakdown rows;
  - say so when the data cannot answer (e.g. no web or session data, no net sales).
- **Honest status:** the loop, limits, log and redaction are tested with a fake client (`tests/unit/test_ask_ai.py`). Quality with the real model (tool choice, groundedness, refusals) is **not known**.

**RAG (`rag/`): two indexes (built)**
| Index | Corpus | Used by |
|---|---|---|
| Business context | One chunk per metric, glossary term, business rule, question tree, section of the domain docs and playbooks, problem-statement question, and dbt table or column definition (559 chunks on the sample) | `search_knowledge` |
| Product catalog | One document per article of `silver.articles`: name, hierarchy, colour, `detail_desc` (2,000 on the sample, ~105k on the real data) | `search_articles`, `similar_articles` |

Retrieval fuses up to three ranked lists with reciprocal-rank fusion (`sum of 1/(60+rank)`; only ranks mix, never raw scores): BM25 keywords, cosine similarity of embeddings, and an **exact-phrase list** (documents containing the query words together and in order, for queries of two or more words; added because a rule chunk for "net sales" only ranked 6th without it). The embedding backend is `fastembed` with `BAAI/bge-small-en-v1.5` (384 dimensions, ONNX, CPU). If the model cannot be loaded the build does **not** fail: it writes a BM25-only index, records `embedding_backend: none`, and every result says so in `index_status` and `notes` (the fallback is unit-tested; it was not needed on the sample). Indexes are Parquet files in `var/rag/` (gitignored) read with NumPy, so no vector database is needed; the tools report `index_status: stale` with the rebuild command when the source changed.

Size and time (2,000-article sample, measured: first build 133 s, rebuild with unchanged text 1.6 s). **Estimates for the real data, not measured:** about 105,000 articles, first embedding 50-60 minutes on this CPU (~30 articles per second), `products.parquet` about 200 MB, about 0.5 GB of memory while loaded; later rebuilds reuse unchanged vectors. Search quality on the synthetic sample is checked by 63 search goldens (25 retrieval-quality bounds, 38 exact checks); on templated synthetic text an unfiltered query can return the wrong department, so use the `index_group` filter.

**Evals**
- **Tool level (implemented):** `evals/<domain>/golden_questions.yml` maps question → tool call → `check_sql` over the silver tables (format in `evals/README.md`); `evals/search` adds 63 goldens for the search tools, and `evals/skills/*/golden_run.yml` one golden run per analysis skill. Free; CI (planned) will run it on the sample.
- **Ask AI level (built, never run against the real API; only with an API key):** 44 questions in `evals/ask_ai/qa_set.yml` across what, why, customer, product, recommendation, definition and out-of-scope, run by `evals/run_ask_ai_eval.py`. **Without a key it prints `skipped: no API key` and exits 0: the status is "skipped", not "passed".**
  - Scoring: deterministic (numbers must match within a tolerance, the answer must be grounded in the tool results and cite its source); there is no LLM judge.
  - Runs on manual trigger because it uses API credits.
  - Target: **≥ 85%**.
- **Recommendation:** MAP@12 on the validation week (first sample result in §10).

---

## 12. Portal

> **Status: built on the sample (Phase 7).** See the [portal tour](../apps/portal/README.md#portal-tour) for screenshots and
> `docs/design/pages/` for a brief per page. Run it with `uv run uvicorn apps.portal.main:app`.

FastAPI + vanilla JS, English, no login. A left menu in three groups; every page opens with one sentence that
states what the data shows, at most four tiles per row, the one chart that proves it, and details collapsed.
Design choices: [`docs/design/redesign-plan.md`](design/redesign-plan.md).

| Group | Page | Content |
|---|---|---|
| Dashboard | Overview | Last complete week against the week before: four tiles, a 26-week line, open alerts |
| | Trends | Metric trend with an optional dimension split. No event is highlighted by default: annotations are yours to add (`apps/portal/events.yml`) and are labelled "not from the data" |
| | Customers | Segments (age, club status, news frequency, channel) and the cohort retention heatmap |
| | Products | Concentration, lifecycle curves, top articles, product search and similar articles |
| Ask & actions | Recommendations | Offline MAP@12 by model and segment; a sample customer's 12 suggestions with reasons |
| | Question board | Why a number changed: exact KPI split, then the segments that drove it |
| | Review desk | Reports from the analysis workflows: draft → reviewed → published, each number tied to its query |
| | Alerts | Rules replayed as of any date; each alert names the segments and ends with one action |
| | Ask AI *(only with an API key)* | Question → answer, with the queries it ran |
| Data architecture | Semantic catalog | Metrics, formulas, rules, glossary, data definitions, lineage (metric → column → source) |
| | Platform | Model lineage, data-check results, definition coverage, data manifest |

No product images: articles are shown as cards with name, hierarchy, colour and description.

### 12.1 Analysis catalog: notes for later
These notes organise analysis pages by **analytics maturity level**. These notes record the 16 pages and how each fits the H&M data. **Design is deferred:** an AI agent will turn them into pages later, using the `build-portal-page` skill. Several pages overlap with the tabs above and can be merged.

| Level | # | Analysis | Fit with H&M data | Merge with |
|---|---|---|---|---|
| — | 00 | Overview | ✅ | Overview |
| 1 · Descriptive | 01 | Descriptive statistics | ✅ Price-index, age and basket distributions | Overview |
| | 02 | Trends | ✅ | Trends |
| | 03 | Comparison | ✅ `compare_periods` | Trends |
| | 04 | Pareto / ABC | ✅ Articles and customers by sales share | Products |
| 2 · Diagnostic | 05 | Drill-down | ✅ Question-tree branches | Question board |
| | 06 | Root cause | ✅ `analyze_rca` | Question board |
| | 07 | Correlation | ✅ e.g. age vs. category mix, price vs. units | New "Analysis lab" |
| | 08 | A/B testing | ⚠️ **No experiments in the data.** Only an observational comparison is possible (e.g. club members vs. others, fashion-news subscribers vs. not), clearly labelled "not a randomised test". The A/A or A/B mechanics can also be demonstrated on the synthetic sample. | Analysis lab |
| 3 · Predictive | 09 | Regression | ✅ e.g. customer spend vs. age, channel, club status | Analysis lab |
| | 10 | Forecasting | ✅ Weekly sales by index group (backlog item) | Trends |
| | 11 | K-means clustering | ✅ Customer clusters on RFM and category mix | Customers |
| 4 · Prescriptive | 12 | What-if & sensitivity | ✅ Move one KPI-tree driver (customers, visits, items, price), see the sales impact | Question board |
| Customer & behaviour | 13 | Customer segmentation | ✅ | Customers |
| | 14 | RFM | ✅ Recency, frequency, monetary (price index) | Customers |
| | 15 | Cohort | ✅ | Customers |
| | 16 | Conversion funnel | ⚠️ **No web events.** A *purchase-journey funnel* is possible instead: 1st → 2nd → 3rd purchase, store-only → omnichannel. | Customers |

---

## 13. Agentic analytics design

### 13.1 Autonomy levels: use the lowest level that works
Based on a common 5-level autonomy scale: in levels 0–2 the developer controls the flow; in levels 3–4 the model does.

| Level | Who controls the flow | In this project | v1? |
|---|---|---|---|
| 0. Single call | Developer | One LLM call with fixed input, e.g. "summarise this alert's evidence in two sentences" | ✅ |
| 1. RAG | Developer | `search_knowledge`, `search_articles`, `similar_articles` | ✅ |
| 2. Workflow | Developer | Packaged analysis skills (§13.3); the alert → `analyze_rca` pipeline; the weekly review. Fixed steps, the LLM only writes the narrative. | ✅ |
| 3. Agent with tools | Model | Ask AI (optional) / Claude Desktop through `fdp_mcp`. The model picks tools, within limits: read-only, `MAX_STEPS=8`, certified metrics only. | ✅ |
| 4. Autonomous agent | Model | **Not in v1.** Agents may *propose* (draft reports, PRs); a human approves (§13.4). | ✗ |

**Rule:** start at the lowest level that answers the question. Move up a level only when evals show the lower level fails. Every level is evaluated (§11 Evals, §14.6).

### 13.2 The five parts of an agentic analytics workspace
Mapped from Microsoft's Power BI Agentic Experiences, as summarised in the posts we reviewed.

| # | Part | In this project | Status |
|---|---|---|---|
| 1 | **Chat with an agent connected to real data** through a semantic-model MCP, answering with the company's definitions | `fdp_mcp` + Ask AI; answers only through certified metrics and data definitions (§7, §8, §11) | ✅ planned |
| 2 | **Drawer of packaged analysis workflows**: how to break down a problem, check the data and build the dashboard, so the agent repeats it correctly | Analysis skills (§13.3), also served as MCP prompts and portal buttons | 🆕 added |
| 3 | **Business notebook**: business rules + data dictionary, so the agent knows e.g. whether net revenue excludes discounts, or whether "active" means 30 or 90 days | Data definitions (§7.1) + glossary (§7.2) + **business rules (§7.6)**, served through `describe_*`, `get_business_rules`, `explain_metric` | 🆕 added |
| 4 | **Review desk**: every agent change under version control and reviewed by a person before it reaches the boss | Review desk (§13.4) + branches, PRs and CI for code | 🆕 added |
| 5 | **Business question board**: split "why did revenue drop?" into branches (channel, region, product) so the agent returns checkable numbers | Question trees (§7.5) + Question board tab | 🆕 added |
| + | Agent builds a report page, then takes a screenshot to check its own work | Playwright screenshot checks for portal pages (§14.6) | 🆕 added |

### 13.3 Analysis skills (packaged analysis workflows)
*Implemented (Phase 6, on the synthetic sample): the 6 skills below exist, are served as MCP prompts (§8), and have golden runs.*

Stored in the Agent Skills format: `.claude/skills/analysis-<name>/SKILL.md`, plus templates. The same files are used three ways:
- by Claude Code during development;
- by the portal agent at runtime;
- as MCP prompts.

Each skill states:
- its steps and the tools to call;
- the question tree it follows;
- the checks to run: totals reconcile with the `'(All)'` row, `data_through` is cited, only certified metrics are used;
- an output template.

| Skill | What it does | Main tools | Output |
|---|---|---|---|
| `analysis-why-sales-changed` | Walks `why_sales_changed`: KPI split, then channel → index group → garment group → age band | `compare_periods`, `analyze_rca`, `get_breakdown` | RCA memo |
| `analysis-weekly-business-review` | KPI tiles, week-over-week changes, open alerts, top drivers | `query_metrics`, `list_alerts`, `analyze_rca` | Weekly memo |
| `analysis-customer-cohort-review` | Retention by cohort, club status and age band | `query_metrics` (customer) | Memo + heatmap data |
| `analysis-assortment-review` | Top sellers and long tail, lifecycle curves, colour trends | product domain tools | Memo |
| `analysis-reco-diagnostics` | MAP@12 by segment vs the popularity baseline; weakest segments | reco domain tools | Memo |
| `analysis-data-health` | Freshness, dbt test results, definition coverage | `get_data_status`, `list_alerts` | Checklist |

Each skill has a **golden run** in `evals/skills/<skill>/golden_run.yml`: fixed inputs and 5 key numbers, exact on the sample. The 6 playbooks in `docs/playbooks/` hold the matching business context; they state **hypotheses to check, not facts about H&M** (the outside knowledge they first contained was removed). The 6 draft reports in `docs/reports/` come from running the skills on the sample; they describe synthetic data and say so.

### 13.4 Review desk (human in the loop)
*Backend implemented (Phase 6): `fdp_mcp.reports` and `docs/reports/`. The portal's Review desk page shows it (Phase 7).*

- **Every agent-written analysis becomes a file:** `docs/reports/<date>-<skill>-<slug>.md`. Its front matter records the question, the skill, `generated_by`, `data_through`, the `status` and `reviewer`, and an `evidence` list: one entry per number with the tool call (`tool`, `args`), the `path` into its result, and the expected `value`.
- **Reports are committed to Git**, so every version and change is tracked. They hold aggregates only, which is allowed under the Kaggle decision.
- **Checker rules, in plain words** (`uv run python -m fdp_mcp.reports check`):
  - every number in the text must be covered by an evidence entry cited in the same sentence, list item or table row, and the number must equal the evidence value after the stated scale and rounding; numbers spelled out in words are refused;
  - headings, code blocks, comments, links and the front-matter title and question are scanned too; only exact labels are exempt (ISO weeks, dates, ids such as BR05 or Q12, real age bands, `top 5`, `(All)` 100%, `MAP@12`, years not followed by a unit);
  - tolerance is **absolute only**, at most 1% of the value, and the scale is one of 1, 100, 0.01, 1000;
  - the checker **re-runs every evidence tool call** and compares the fresh value with the report; `data_through` must match; the report must say the data is synthetic, and channel evidence needs the BR05 (assumed mapping) caveat.
- **Status flow:** `draft` (written by an agent, no reviewer) to `reviewed` (a person's name, a timestamp and a SHA-256 content hash of the body and evidence) to `published` (the check passes with the evidence re-run; `--no-rerun` is refused for publishing). A reviewed or published report fails the check with "content changed after review" if the body or evidence no longer match the hash.
- **What this guarantees, and what it does not:** it guarantees that no agent can move a report forward through the MCP tools (the review commands are not exposed there), that a number which no tool produced is caught, and that an edit after review is noticed. It does **not** authenticate anyone: it is a tripwire against accidents and silent changes, **not a security boundary**. Someone with file access can still edit the file, type a human-looking name or recompute the hash. The real control is that a person reads the report and Git history shows who committed the status change.
- **Code written by coding agents** goes through a branch, a PR and CI, never straight to `main`.
- This is an Inform/Approve control with an append-only action log.

---

## 14. Building with agents (agent-ready repository)

This section covers the five topics of agentic coding: **AGENTS.md, MCP, Agent Skills, Context management, Testing & verification**. It also adds specialised subagents, and a showcase folder `agentic/` (§14.7) that shows how all of this is set up to execute the plan.

### 14.1 AGENTS.md
- **Root `AGENTS.md`** is the single instruction file for any coding agent (Claude Code, Codex, Cursor, Copilot). `CLAUDE.md` only imports it (`@AGENTS.md`) and adds Claude-specific notes.
- **Short:** about 150 lines at most, linking out to `docs/` instead of copying them.
- **Nested `AGENTS.md`** files in `warehouse/dbt/`, `semantic/`, `mcp_server/`, `apps/portal/` and `reco/` hold local rules. The file closest to the code being edited wins.
- **Contents:**
  - project map;
  - setup and commands (build, test, lint, `--check`);
  - conventions (link to `docs/conventions.md`);
  - definition of done: checks pass **and** a build-log entry is written (§15);
  - **hard rules:**
    - never commit or print raw data;
    - "price index", never currency;
    - never sum breakdown rows;
    - ISO weeks;
    - clients never send SQL;
    - serving is read-only;
    - every new column needs a data definition, and every metric needs `depends_on`.

### 14.2 MCP: two roles
| Role | Server | Used by |
|---|---|---|
| **Product** | `fdp_mcp`: semantic layer, data definitions, question trees, analysis prompts | Analysts' agents: Claude Desktop/Code, the portal's Ask AI |
| **Development** | The same `fdp_mcp`, registered in the repo's `.mcp.json` | Coding agents check numbers while they build (e.g. a new mart against an existing metric) without writing ad-hoc SQL |

Optional during Phase 0 profiling: a read-only DuckDB MCP server on the sample warehouse, for open-ended exploration.

### 14.3 Agent skills: how to build
Agent Skills format: a folder with `SKILL.md` (front matter `name` and `description`), plus optional scripts and templates. Only a skill's description is loaded until the skill is needed, so skills cost little context.

| Skill | Used for |
|---|---|
| `run-phase` | Orchestrate a roadmap phase from its plan: delegate steps, run the gates, close with log and retro |
| `build-dbt-model` | Silver or gold model or mart: layers, naming, vars, tests, contract |
| `build-data-definitions` | Write or review column definitions (data dictionary) |
| `build-metric` | Add or change a metric: formula, `depends_on`, additivity, golden question, change log |
| `build-business-rule` | Add or change a BR-xx rule, wired to a dbt var and a test |
| `build-question-tree` | Turn "why did X change?" into a tree with a KPI split and branches |
| `build-add-domain` | Checklist for a new domain: marts, YAML, tree, evals, docs, Airflow, portal |
| `build-mcp-tool` | New MCP tool or prompt: pure SQL builder, tests, LLM-facing description |
| `build-airflow-dag` | Add a pipeline stage to the DAG, `FDP_STAGES`, DuckDB pool, integrity test |
| `build-portal-page` (UI/UX) | Page brief, layout from `docs/design/ui-guidelines.md`, charts, states, accessibility, screenshot check |
| `build-eval-case` | Golden questions, rule tests, skill golden runs, Ask AI QA cases |
| `build-analysis-skill` | Package a repeatable analysis as an `analysis-*` skill (Phase 6) |
| `optimize-performance` | Measure-first speed and memory work for dbt, DuckDB, tools, reco, RAG, pages |
| `review-code` | Review checklist and report format |
| `audit-alignment` | Cross-project consistency audit and report |
| `ops-verify-and-log` | Pick and run the checks for what changed; write the build-log entry |

### 14.4 Specialised subagents (one agent per job)
Defined in `.claude/agents/<name>.md`, each with its role, owned paths, skills, rules and report format.

| Agent | Job | Owns | Never |
|---|---|---|---|
| `data-engineer` | **Build & optimise the data pipeline**: download, sample, dbt silver/gold/marts, data definitions, Airflow DAG | `scripts/` (data), `warehouse/data/`, `warehouse/dbt/`, `warehouse/orchestration/` | Edit `semantic/` |
| `app-engineer` | **Build & optimise Python apps**: MCP server and tools, recommendations, RAG, portal API, optional Ask AI | `mcp_server/`, `reco/`, `rag/`, `apps/portal/*.py` | Invent definitions in code |
| `semantic-steward` | **Semantic layer, rules and definitions review**: metrics, glossary, business rules, question-tree structure | `semantic/`, domain change logs | Edit mart SQL |
| `business-analyst` | **Frame and answer business problems**: problem statement, KPI and question trees, playbooks, analysis skills, draft reports | `docs/problem-statement.md`, `docs/playbooks/`, `docs/reports/` | Write SQL or pipeline code |
| `ui-ux-builder` | **Portal UI/UX**: guidelines, pages, charts, accessibility, screenshots | `apps/portal/static/`, `docs/design/` | Compute business numbers in JavaScript |
| `qa-eval-engineer` | **Evals and tests from the data and rules**: golden questions, rule tests, skill golden runs, Ask AI evals; runs verification; writes the build log | `tests/`, `evals/`, `logs/build-log.md` | Fix product code itself |
| `code-reviewer` | **Read-only review**: correctness, SQL safety, privacy, performance | — (read-only) | Edit files |
| `alignment-auditor` | **Checks that all agents' outputs agree** with each other and with the decision log | `logs/alignment/` | Fix things itself (it assigns) |
| `docs-writer` | README, docs, ADRs, retros | `README.md`, `docs/`, `agentic/README.md`, `agentic/retros/` | Change numbers or definitions |

The **main session is the orchestrator** (skill `run-phase`), because subagents can't start other subagents. It is the only writer of `logs/build-log.md` and `notes/overnight-notes.md`.
When the native subagent types are not registered in a session, it spawns general-purpose agents told to read `.claude/agents/<name>.md` and act as that agent (same roles and owned paths).

**Ownership in practice:** the semantic-steward owns `semantic/**`, but the QA agent flips `status: certified` after the golden questions pass and the orchestrator may make one-line wording fixes there; both are logged.

Typical flows:
- **Build a feature:** `data-engineer` → `semantic-steward` → `app-engineer` → gates.
- **Answer a business question:** `business-analyst` (MCP tools only) → draft report → review desk.
- **Gates at the end of every phase:** `qa-eval-engineer` verifies → `code-reviewer` reviews → `alignment-auditor` audits → `docs-writer` updates docs and writes the retro.

### 14.5 Context management
- **Layered context:**
  1. `AGENTS.md`: always loaded, short.
  2. Nested `AGENTS.md`: loaded per folder.
  3. Skills: loaded only when relevant.
  4. Docs and data: fetched through tools when needed.
- **Facts come through tools, not pasted text.** Metrics, column definitions and numbers are fetched with `list_metrics`, `describe_column`, `search_knowledge` and the query tools. Tool output is capped (`MAX_ROWS=300`), with a summary first.
- **One task = one plan + one log entry.** Start a fresh session per phase. The README's decision log and the build log are the long-term memory, not the chat history.
- **Runtime agent:** prompt caching for the system prompt and tool definitions, `MAX_STEPS=12`, trimmed tool results.
- **Secrets stay out of context:** `.env` is never read into prompts, and gitleaks runs in pre-commit and CI.

### 14.6 Testing & verification
| Layer | Check | When |
|---|---|---|
| Code | ruff, unit tests | Pre-commit, Claude Code hooks, CI |
| Data | dbt tests, model contracts, **data-definition coverage** (`check_definitions.py`) | `dbt build`, CI |
| Semantics | `--check`: YAML ↔ data definitions ↔ database ↔ question trees | CI |
| Numbers | Golden questions vs `check_sql` | CI on the sample; locally on full data |
| Agent | QA-set accuracy and groundedness; golden runs of the analysis skills | Manual workflow (uses API credits) |
| UI | Playwright opens every portal tab, saves screenshots to `var/screenshots/`, and fails on console errors. The agent reviews the screenshots. | Phase 7 onward, CI |
| Human | Review desk for analyses; PR review for code | Before publishing or merging |

**Claude Code hooks** (`.claude/settings.json`):
- after a file edit, run ruff on the changed files;
- before a task ends, run the fast unit tests.

Hooks **warn only**; they never block. A warning must be copied into the build-log entry, and the task is logged as ⚠️ partial until the check passes.

### 14.7 The `agentic/` folder: showcasing the agent setup
**Purpose:** one visible place that shows *how* the AI agents are set up and driven to build this project. It is part of the portfolio, as important as the platform itself.

| Path | Contents |
|---|---|
| `agentic/README.md` | Diagram and map of the whole setup: `AGENTS.md` → skills → subagents → hooks → build log. Links to the real files. Explains how to run one phase with an agent, step by step. |
| `agentic/plans/phase-NN-<name>.md` | One executable plan per roadmap phase: goal, entry criteria, steps (owner agent, skills, acceptance check), checks, Airflow stage, done-when, and the **kickoff prompt** that starts it, so the run can be repeated. |
| `agentic/retros/phase-NN.md` | Short notes after each phase (or phase group, e.g. `phases-00-04.md`): what the agent got wrong, and what was changed in skills or `AGENTS.md` because of it. |
| `agentic/tools/` | `check_agent_setup.py` (agents ↔ skills ↔ plans ↔ rosters ↔ hooks) and `check_docs.py` (Markdown links, anchors, fences) |

**Where the real files stay**
- **Tool-required locations don't move:** `AGENTS.md` at the root; skills, subagents and hooks in `.claude/`; the MCP config in `.mcp.json`.
- `agentic/README.md` links to them, so nothing is duplicated.
- **Domain knowledge stays in `docs/` and `semantic/`,** because people, agents and the RAG index all read them from there.

**How a phase is run**
1. Open `agentic/plans/phase-NN-*.md` and paste its **Kickoff prompt** into Claude Code.
2. The agent works through the plan, using the subagents and skills it names.
3. Checks run; hooks warn on any failure.
4. The `qa-eval-engineer` agent writes the `logs/build-log.md` entry; `alignment-auditor` checks that every agent's output agrees.
5. A person reviews the PR.
6. The phase closes with a short retro in `agentic/retros/`.

---

## 15. Build & test log

Every finished task, by a person or an agent, is **tested and logged**.

- **`logs/build-log.md`** (local only): one entry per task, newest first.
- **`logs/runs/<YYYY-MM-DD>_<task>.txt`** (gitignored): raw command output, referenced from the entry.
- **Rules:**
  - a task isn't done without a log entry;
  - failing or skipped checks are logged as such, never hidden;
  - the `ops-verify-and-log` skill and the `qa-eval-engineer` agent write entries in this format.

Entry template:
```markdown
## 2026-12-07 · Phase 0 · fetch_data.py
- **By:** Project maintainer
- **Changed:** scripts/fetch_data.py, warehouse/data/snapshot.json
- **Checks:**
  - `uv run pytest tests/unit -q` → 12 passed
  - `uv run python scripts/fetch_data.py --verify` → 3/3 hashes match
- **Result:** ✅ done | ⚠️ partial | ❌ failed
- **Notes / next:** …
```

---

## 16. Roadmap

| Phase | Status | Deliverables | Done when |
|---|---|---|---|
| **0. Data & discovery** | done on sample (real download pending) | `fetch_data.py` (Kaggle API → Parquet, CSV hashes in `snapshot.json`). Profile row counts, date range, channel behaviour around March 2020, duplicates, null ages, price distribution. Write `docs/data-discovery.md` and `docs/problem-statement.md`. Build `make_sample.py`. | Data quirks documented; KPI list frozen; sample committed |
| **1. Scaffold + agent setup** | partial (no pre-commit, git, CI yet) | Repo tree, `pyproject.toml`, pre-commit, `conventions.md`, `git init`. Agent setup: `AGENTS.md` (+ nested), `CLAUDE.md`, `.mcp.json`, the `build-*` skills, subagents, hooks (warn only), `logs/build-log.md`, `docs/design/ui-guidelines.md`, and the **`agentic/` showcase** (README + plans and kickoff prompts for every phase) | `uv run pytest` passes (empty run); hooks fire; first build-log entry |
| **2. dbt medallion: `sales`** | done on sample | Sources (full and sample targets), silver, `dim_customer`, `dim_article`, `dim_date`, `fact_sales_line`, `fact_visit`, the 4 sales marts, contract and singular tests; **data definitions for every silver column** + `check_definitions.py` + generated `docs/data-dictionary.md` | `dbt build -s +tag:sales` passes on both targets; definition coverage 100% |
| **3. Semantic + MCP core** | done on sample | `semantic/sales/metrics.yml` (with `formula`, `depends_on`, `additivity`, `status`), `semantic/glossary.yml`, **`semantic/business_rules.yml`** (BR01–BR10), `fdp_mcp` with the 7 core tools + `describe_table`/`describe_column`/`get_business_rules`, unit tests, `--check` (YAML ↔ definitions ↔ DB) | Claude Desktop answers "sales by index group last month" correctly |
| **4. `customer` + `product` + analytics** | done on sample | Marts and YAML for both; breakdown, trend, compare and RCA tools (including the KPI-tree split); alerts A1/A2/A5/A8/A9; **question trees** + `get_question_tree`; golden questions | Integration golden tests pass; RCA explains spring 2020 along `why_sales_changed` |
| **5. Recommendations** | done on sample (certified on synthetic data only; real-data evaluation pending) | `reco/` baselines, `reco.reco_*` tables, MAP@12 evaluation, `reco` domain (3 marts, 6 metrics), the `recommend_for_customer` and `get_customer_profile` tools, A10 | Blended baseline beats popularity on MAP@12: **met only barely on the sample** (0.0247 vs 0.0231) and not against age-band popularity |
| **6. RAG + Ask AI + analysis skills** | done on sample (Ask AI tested with a fake client only; its eval skipped for lack of an API key) | Playbooks; business and product indexes; `search_knowledge`, `search_articles`, `similar_articles`; optional `apps/portal/ask_ai.py` (Claude API, hidden without a key); QA set and eval runner; **`analysis-*` skills** (+ MCP prompts, golden runs); **review desk** (`docs/reports/`, status flow, pre-checks) | Every skill's golden run passes: **met on the sample**. With an API key, Ask AI eval ≥ 85%: **not run** |
| **7. Portal** | done on sample | 11 tabs (incl. Question board, Review desk; Ask AI only with a key), lineage view, Playwright screenshot tests | Local demo runs end to end; screenshots reviewed |
| **8. CI + polish** | partial (workflows not yet run on GitHub; no ADRs) | `ci.yml` (on the sample), `evals.yml`, README with diagram, screenshots, quickstart and demo script; ADRs | CI passes from a fresh clone |
| **9. Stretch** | planned | See [backlog](#backlog) | — |

Status is as of 2026-12-07; verification numbers per phase are recorded in the local `logs/build-log.md`. "Done on sample" never means "tested on the real data".

**Airflow:** all six stages (ingest, transform, semantic, ml, search, quality) are on by default — see `warehouse/orchestration/airflow/README.md`. The DAG commands were run on an empty warehouse; real Airflow (WSL2) has not run it.

**Every phase ends the same way:** run the checks for that phase (§14.6), then append a `logs/build-log.md` entry (§15).

The commands to run the platform are in the [README](../README.md#run-the-demo); a guided tour is in [demo.md](demo.md).

---

## 17. Decision log

The append-only decision history is in [decisions.md](decisions.md).

---

## 18. Open questions & brainstorm

### Open questions (resolve in Phase 0–1)
- [x] **Project name:** `fashion-data-ai-platform`; prefix `fdp_`; Python package `fdp_mcp` (decided 2026-12-07).
- [x] **Kaggle rules:** the public repo shows **code only, plus derived aggregates** in docs and screenshots. Raw data is never committed or displayed; users download it themselves with `fetch_data.py` (decided 2026-12-07).
- [ ] **`sales_channel_id`:** values are `1` and `2`. Assumed 1 = Store, 2 = Online (BR05, `confirmed: false`). **Still open**: the synthetic sample cannot confirm it; run the spring 2020 check in §2 on the real data, then set `confirmed: true`.
- [x] **Images:** not downloaded; structured data only (decided 2026-12-07).
- [x] **Week definition:** **ISO week** (Monday start, `date_trunc('week', ...)` in DuckDB) (decided 2026-12-07). The reco validation window stays at 2020-09-16 → 2020-09-22: 7 days, not tied to the calendar week.
- [ ] **Visit definition:** is customer × day × channel good enough, and what caveat should go in the docs?
- [ ] **Hardware:** is 16 GB RAM enough for a full `dbt build` and the product embeddings? Extrapolated from scale builds: yes with `memory_limit` 10 GB and >= 20 GB free disk; not measured on real data.
- [ ] **Agent eval target:** is ≥ 85% right? How large should the QA set be?
- [ ] **Hosting:** local demo only, or a hosted read-only portal running on the synthetic sample (see backlog)?
- [x] **Power BI agentic workspace, part 3 of 5:** the business notebook (business rules + data dictionary), added as §7.6 (decided 2026-12-07).
- [x] **Hooks strictness:** warn only (decided 2026-12-07).
- [x] **Business rule values:** BR01–BR10 approved as proposed (decided 2026-12-07). BR05 cannot be confirmed: the project ships without the real data (decision 2026-12-08).
- [x] **BR11 / BR12 approval:** approved on 2026-12-08, values unchanged.
- [ ] **BR05 confirmation:** see `sales_channel_id` above. Until then every channel result carries the caveat.
- [ ] **Club member values (N4):** `ACTIVE / PRE-CREATE / LEFT CLUB` come from the model's memory of the dataset, not from the data; confirm in the real-data profile.
- [ ] **BR03 strict 6 months?** The approved start 2019-03-01 is ~5.4 months after the data start. A strict 6 months would be 2019-04-01 (rule + var + test). Default: keep.
- [ ] **`ruff format`:** only `ruff check` is enforced (N9). Format everything once and enforce it, or leave it? Decide in Phase 8.
- [ ] **`pii` in data definitions:** boolean or `pseudonymised` string? The YAML files hold both and no check enforces either (alignment finding 18).
- [ ] **Recommendation blend weights:** hand-set and untuned; on the sample the blend barely beats popularity and does not beat age-band popularity. Tune on the real data (using a validation week that is not the test week), or move the LightGBM ranker up the backlog?
- [ ] **Real-data evaluation of `reco`:** run `reco.evaluate` and `reco.baselines` on the full data (timings are estimates), then the reco goldens with `FDP_TARGET=full`; the independent SQL for `bought_together` and `blend` has a 90-day self-join never tried at full scale.
- [x] **Reco table location:** schema `reco`, not `gold.reco_*` (decided 2026-12-07).
- [x] **Kaggle authentication:** any of four methods (decided 2026-12-07, N8).
- [ ] **Ask AI against the real API:** run `evals/run_ask_ai_eval.py` once with an `ANTHROPIC_API_KEY` (44 questions, bar >= 85%); until then Ask AI quality is unknown.
- [ ] **Percent unit consistency across tools:** percent fields are ×100 in `analyze_rca` and `compare_periods` but fractions in `query_metrics`; `query_metrics` rounds to 4 decimals and `get_breakdown` does not. Unify or label (N78).
- [ ] **Cohort-retention tool:** the analysis skill for cohorts has no retention tool to call (and `lifecycle` is not queryable); add one or accept the gap (N78).
- [ ] **Real-data embedding build time:** the ~105k-article product index is estimated at 50-60 minutes and ~200 MB; run it once and record the measured numbers (N77).
- [ ] **WSL2:** is WSL2 available on the machine that will run Airflow? Airflow is optional; everything also runs from the CLI.

### Backlog
_⏳ Not in v1._

| Idea | Value | Effort |
|---|---|---|
| LightGBM ranker over the baseline candidates | Higher MAP@12; real ML depth | L |
| dunnhumby Complete Journey as a `campaign` domain (CC0) | Campaign and coupon uplift questions, typical CRM analytics work; proves "new domain = no server code" | M |
| REES46 events as a `funnel` domain | Session funnel at scale | M |
| Demand forecast by garment group (statsforecast) | Planning use case | M |
| Free hosted demo on the synthetic sample, using a native Python runtime (e.g. Render free tier) rather than Docker | Recruiters can click a link | M |
| Postgres as a second dbt target | Shows the project isn't tied to one warehouse | M |
| Weekly narrative briefing (an MCP prompt) | Automatic insights | S |
| Export `metrics.yml` to MetricFlow/OSI format | Interoperability | S |
| Analysis lab pages from the 16-page catalog (§12.1): correlation, regression, clustering, what-if, observational "A/B" | Covers all four analytics maturity levels | M–L |

### Brainstorm notes
_Add new ideas here with a date, then promote them to the decision log or backlog._

---

## 19. Design patterns used

Patterns the platform is built on, and where each lives in this repo:

| Pattern | Where |
|---|---|
| Naming, schemas, four-mart contract per domain, breaking-change policy | `docs/conventions.md`, §7.4 |
| Contract tests and custom schema naming | `warehouse/dbt/macros/test_mart_contract.sql`, `warehouse/dbt/macros/generate_schema_name.sql` |
| Metrics as YAML (`tables`, `dimensions`, `period_base`, `period_ratio`) | `semantic/<d>/metrics.yml`, §7 |
| Pure SQL builders + YAML-validated identifiers + bound parameters; `validate_spec`/`validate_db` and `--check` | `mcp_server/src/fdp_mcp/sql_builders.py`, `registry.py`, `server.py` |
| Alert shape `{id, rule, severity, title, evidence, cause, action}`, per-rule status, snapshot cache | `mcp_server/src/fdp_mcp/alerts.py`, §9 |
| `ContextVar` scope (demonstration only, enforced in the application) | `mcp_server/src/fdp_mcp/scope.py` |
| MCP tool functions reused as LLM tools; step, row and daily limits; JSONL log | `apps/portal/ask_ai.py`, §11 |
| Lineage and test status read from dbt `manifest.json` and `run_results.json` | `apps/portal/routers/platform_info.py`, §12 |
| Golden-question evals (question, expected tool call, independent check SQL) | `evals/<d>/golden_questions.yml`, `tests/integration/test_golden_questions.py` |
| Fake-spec fixture so unit tests need no database | `tests/conftest.py` |

**Deliberately left out:** postgres_fdw and incremental macros (frozen data only needs `table` materialisation), source switching, anonymisation (IDs are already hashed), OS-specific secret lookup (replaced by `.env` + `python-dotenv`), and backfill scripts.

---

## 20. Verification plan

Status: the sample-data parts run today (unit tests, `dbt build --target sample`, `--check`, integration and golden questions, definitions coverage,
`check_docs.py`, `check_agent_setup.py`). Full-data runs, RAG, Ask AI evals, skill golden runs, Playwright and CI are planned.

- `uv run ruff check . && uv run pytest tests/unit`: SQL builders, registry validation, RCA maths (on fixtures with known contributions), alert rules, MAP@12 implementation (against hand-computed cases), RAG ranking. No data needed.
- `dbt build --target sample`, then `python -m fdp_mcp.server --check` (exit 0), then `pytest tests/integration` on the sample. **This is what CI runs.**
- **Full data, locally:**
  - `fetch_data.py` (hashes match).
  - `dbt build --target full`.
  - Golden questions on the full data.
  - `python -m reco.evaluate`: MAP@12 report, where the blend beats popularity.
- `python evals/run_ask_ai_eval.py` (only with an API key): accuracy and groundedness report under `var/evals/`.
- Without an API key: the portal starts, the Ask AI tab is hidden, and every other tab works.
- `--check` confirms every business-rule value equals its dbt var.
- `python scripts/check_definitions.py`: 100% of silver columns defined; `--check` passes, so every `depends_on` resolves.
- Golden runs of every `analysis-*` skill: key numbers match, and the report lands in `docs/reports/` as `draft`.
- `pytest tests/ui`: Playwright screenshots of all portal tabs, with no console errors.
- Every phase leaves a `logs/build-log.md` entry listing the commands run and their results.
- `python agentic/tools/check_agent_setup.py` and `python agentic/tools/check_docs.py` pass; each phase also leaves an alignment report in `logs/alignment/`.
- Airflow: `python -m py_compile warehouse/orchestration/airflow/dags/fdp_build_pipeline.py` everywhere; `pytest tests/orchestration -q` and one triggered run in WSL2.
- **Manual:**
  - Register the MCP server in `.mcp.json` and ask Claude Code "Why did sales drop in March 2020?". The answer should come from `analyze_rca`, split along the KPI tree and by channel, and cite `data_through`.
  - Ask "Recommend something for customer X and explain why".
  - Click through every portal tab.
- **Fresh clone:** clone into an empty folder and follow quickstart Option B with no Kaggle account. The portal should run on the sample.

---

## 21. References

- H&M competition: https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations
- H&M dataset overview (RelBench): https://relbench.stanford.edu/databases/hm
- H&M dataset write-up: https://www.shaped.ai/blog/h-m-dataset-powering-personalized-fashion-recommendations-at-scale
- dunnhumby Complete Journey (backlog domain): https://cran.r-project.org/web/packages/completejourney/index.html
- Semantic layer + MCP pattern: https://cube.dev/articles/analytics-mcp-server
- dbt MCP server: https://docs.getdbt.com/blog/introducing-dbt-mcp-server
- Modern data platform layers: https://bigdataboutique.com/blog/modern-data-platform
- AGENTS.md (open format for coding-agent instructions): https://agents.md
- Model Context Protocol: https://modelcontextprotocol.io
- Agent Skills (Claude docs): https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview
