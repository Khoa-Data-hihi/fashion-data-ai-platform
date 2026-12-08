# fdp_mcp: the MCP server of the platform

`fdp_mcp` serves the governed semantic layer (`semantic/`) and the gold marts to Claude Desktop, Claude Code and
other MCP clients over stdio. Clients never send SQL: they call twenty fixed tools, and the server builds the SQL from
the validated YAML plus bound parameters. Design: root README sections 7, 8 and 9. Local rules: [AGENTS.md](AGENTS.md).

## Architecture

```mermaid
flowchart LR
    C[MCP client<br/>Claude Desktop / Code] -->|stdio| S[fdp_mcp.server<br/>20 tools]
    S --> R[registry<br/>semantic/*/metrics.yml<br/>glossary, rules, trees]
    S --> B[sql_builders<br/>pure: spec + args -> SQL + params]
    B --> D[(DuckDB, read_only<br/>gold marts)]
    S --> M[dbt manifest.json<br/>data definitions]
    S --> N[analysis + rca<br/>breakdown, trend, compare, RCA]
    S --> A[alerts<br/>A1, A2, A5, A8, A9, A10]
    R -. validated by .-> K[--check]
    D -. validated by .-> K
    M -. validated by .-> K
```

| Module | Role |
|---|---|
| `env.py` | Settings from environment and `.env` |
| `registry.py` | Loads and validates the semantic YAML (`validate_spec`, `validate_db`, rules vs dbt vars) |
| `sql_builders.py` | Pure builders and row shapers (period mart, daily mart, ratios) |
| `db.py` | Read-only DuckDB, timeout, row cap |
| `scope.py` | Optional per-dimension scope (`FDP_SCOPE`), forced filters |
| `rca.py` | Pure RCA maths: additive contributions, mix vs rate, log-mean (LMDI) KPI split, drill-down, series summary |
| `analysis.py` | `get_breakdown`, `get_trend`, `compare_periods`, `analyze_rca`, `get_question_tree` |
| `alerts.py` | Rule-based alerts A1, A2, A5, A8, A9, evaluated as of `as_of` (default: the frozen clock), and A10 (recommendation quality, latest evaluation) |
| `customers.py` | `recommend_for_customer` and `get_customer_profile`: one customer's ranked list or purchase aggregates, bound parameters only |
| `definitions.py` | Column definitions from `warehouse/dbt/target/manifest.json` |
| `search.py` | `search_knowledge`, `search_articles`, `similar_articles` over the local RAG indexes (`rag/`, files in `var/rag/`) |
| `tools.py`, `server.py` | Tool functions, MCP registration, `--check`, `--list-tools` |

## Tools

Every result carries `data_through`, the status of each metric (`draft` or `certified`), `truncated` and `notes`.
Errors are explicit and list the valid options.

| Tool | Use it for | Example call |
|---|---|---|
| `list_metrics(domain)` | Metric and dimension catalog, status, which tool can query what | `list_metrics("sales")` |
| `list_periods(domain, period_type)` | Valid labels (`ltd`, ISO `week`, `month`) and partial periods | `list_periods("sales", "week")` |
| `query_metrics(metrics, period_type, periods?, breakdown?, filters?, domain)` | Period values, total or split by ONE dimension | `query_metrics(["sales","online_share"], "ltd", breakdown="sales_channel")` |
| `query_daily(metrics, start_date, end_date, grain, group_by?, filters?, domain)` | Trends and combinations, additive metrics only | `query_daily(["sales"], "2020-03-01", "2020-03-31", "week", ["sales_channel"])` |
| `get_data_status(domain)` | Data date, row counts, frozen clock | `get_data_status("sales")` |
| `explain_metric(metric, domain)` | Definition, formula, source columns with definitions, rules, caveats | `explain_metric("online_share")` |
| `list_alerts(as_of?, lookback_weeks?)` | A1 data age, A2 dbt failures, A5 weekly drop of 30% or more, A8 daily z-score, A9 online-share shift (with RCA causes), A10 blend below popularity on MAP@12 | `list_alerts("2020-04-05")` |
| `get_breakdown(metric, period_type, period, dims[], domain)` | One period split by one dimension (period mart) or several (daily mart, additive only) | `get_breakdown("sales", "week", "2020-W14", ["sales_channel", "index_group"])` |
| `get_trend(metric, grain, start, end, dim?, domain)` | Series with min, max, last and largest change; non-additive metrics need week or month | `get_trend("sales", "week", "2020-03-02", "2020-04-05")` |
| `compare_periods(metric, period_type, p1, p2, dim?, domain)` | Two periods, absolute and percent change, rows ranked by contribution | `compare_periods("sales", "week", "2020-W10", "2020-W14", "sales_channel")` |
| `analyze_rca(metric, period_type, p1, p2, tree?, dims?, domain)` | Ranked drivers: contributions, mix vs rate, KPI split, drill-down | `analyze_rca("sales", "week", "2020-W10", "2020-W14")` |
| `get_question_tree(id)` | A validated question tree: decomposition, branches, stop rule | `get_question_tree("why_sales_changed")` |
| `describe_table(table)` | Data dictionary of a table | `describe_table("silver.transactions")` |
| `describe_column(table, column)` | One column's definition and the metrics that use it | `describe_column("silver.transactions", "price")` |
| `get_business_rules(topic?)` | Rules BR01..BR12 with values, reasons, confirmation state | `get_business_rules("mapping")` |
| `recommend_for_customer(customer_id, k=12)` | Top-k recommendations of ONE customer (blend baseline, latest serving run): rank, article, reason, article attributes | `recommend_for_customer("<64-char customer hash>", 12)` |
| `get_customer_profile(customer_id)` | Purchase aggregates of ONE customer: dates, visits, channel split, top 3 groups, activity flags | `get_customer_profile("<64-char customer hash>")` |
| `search_knowledge(query, k=5, kind?)` | Background, playbooks, docs, rules, glossary, question bank, column definitions, by meaning plus keywords; each chunk has `source`, `kind`, snippet, score | `search_knowledge("what does active customer mean", 3)` |
| `search_articles(query, filters?, k=10)` | Products from a free-text description, optional exact filters `index_group`, `product_group`, `product_type`, `colour_group`; attributes only | `search_articles("black wide-leg trousers", {"index_group": "Ladieswear"})` |
| `similar_articles(article_id, k=10)` | Nearest articles by text embedding; never the article itself | `similar_articles("0108775015", 5)` |

### Example outputs (aggregates only, abbreviated)

`query_metrics(["sales", "online_share"], "ltd", breakdown="sales_channel")` on the sample warehouse:

```json
{
  "domain": "sales", "period": {"period_type": "ltd", "periods": ["LTD"]}, "breakdown": "sales_channel",
  "data_through": "2020-09-22", "truncated": false, "row_count": 2,
  "metrics": [{"id": "sales", "unit": "price index", "status": "certified"}, {"id": "online_share", "unit": "%", "status": "certified"}],
  "data": [
    {"period": "LTD", "value": "Store",  "metrics": {"sales": 4472.5887, "online_share": 0.0}, "display": {"online_share": "0.0%"}},
    {"period": "LTD", "value": "Online", "metrics": {"sales": 1965.0361, "online_share": 1.0}, "display": {"online_share": "100.0%"}}
  ],
  "notes": ["Money values are a price index (BR01), not currency; sales are gross, net sales is not available.",
            "CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed: ... State this caveat in the answer.",
            "Breakdown rows by sales_channel must never be summed to a total: ..."]
}
```

`query_daily(["sales"], "2020-03-01", "2020-03-31", "week", ["sales_channel"])`:

```json
{"period": {"start_date": "2020-03-01", "end_date": "2020-03-31", "grain": "week"}, "group_by": ["sales_channel"],
 "data": [{"period_start": "2020-03-02", "sales_channel": "Online", "metrics": {"sales": 23.4132}}, "..."],
 "notes": ["Buckets are ISO weeks (Monday start), keyed by period_start; ..."]}
```

`analyze_rca("sales", "week", "2020-W10", "2020-W14")` (abbreviated; the spring-2020 store closure):

```json
{"metric": "sales", "total_change": {"p1": 80.70, "p2": 50.66, "abs": -30.04, "pct": -37.22},
 "branches": [{"dimension": "sales_channel", "kind": "contribution", "explains_pct": 115.3, "sum_contributions": 1.0,
               "top_drivers": [{"value": "Store", "change": -34.64, "explains_pct": 115.3},
                               {"value": "Online", "change": 4.6, "explains_pct": -15.3}]}, "..."],
 "kpi_split": {"applicable": true, "sum_contributions": -30.04, "residual": 0.0,
               "drivers": [{"driver": "active_customers", "explains_pct": 53.2}, {"driver": "visits_per_customer", "explains_pct": 26.7},
                           {"driver": "avg_item_price", "explains_pct": 13.2}, {"driver": "items_per_visit", "explains_pct": 6.8}]},
 "stopped_because": "sales_channel=Store explains 115.3% of the change inside the total (stop rule: ...)",
 "caveats": ["Money values are a price index (BR01) ...", "CAVEAT BR05 (Channel mapping) is ASSUMED ..."]}
```

A refusal (two dimensions on a non-additive metric):

```text
Metric 'visits' cannot be built from the daily mart: it is non_additive (distinct counts cannot be summed over days or across dimensions). Use ONE dimension ...
```

A refusal (a draft metric while certification is required; all sales, customer and product metrics are certified, so this shows only in the certified-gate test with a temp copy of the semantic layer):

```text
Metric 'sales' is draft, not certified, and this server serves certified metrics only (FDP_REQUIRE_CERTIFIED=true). ...
```

`recommend_for_customer("<customer hash>", 3)` (abbreviated; one customer, no images, id shortened here):

```json
{"customer_id": "001a6cd6...", "model": "blend", "run_id": "serving_2020-09-22", "as_of_date": "2020-09-22",
 "data_through": "2020-09-22", "k": 3, "row_count": 3, "truncated": false,
 "data": [{"rank": 1, "article_id": "0767635002", "score": 0.142857, "reason": "repurchase",
           "reason_detail": "the customer's own earlier articles, recency-weighted", "product_name": "Iris dress",
           "product_type": "Dress", "product_group": "Garment Full body", "index_group": "Ladieswear",
           "colour_group": "White", "department": "Ladies Dresses"}, "..."],
 "notes": ["baseline recommender (popularity / repurchase / bought-together blend): ...", "`score` is a fused rank score, comparable only inside this customer's list.", "..."]}
```

`get_customer_profile("<customer hash>")` (abbreviated; aggregates only, no purchase lines):

```json
{"customer_id": "001a6cd6...", "as_of_date": "2020-09-22", "data_through": "2020-09-22",
 "attributes": {"age_band": "35-44", "club_member_status": "ACTIVE", "fashion_news_frequency": "REGULARLY"},
 "purchases": {"first_purchase_date": "2019-11-06", "last_purchase_date": "2020-08-31", "days_since_last_purchase": 22,
               "visits": 25, "lines": 59, "sales": 2.2735, "sales_unit": "price index"},
 "channels": [{"sales_channel": "Online", "visits": 8, "lines": 11, "sales": 0.5079, "visit_share": 0.32}, "..."],
 "preferred_channel": "store",
 "top_product_groups": [{"value": "Garment Upper body", "sales": 0.9642, "sales_share": 0.4241, "lines": 16}, "..."],
 "top_index_groups": ["..."], "top_colour_groups": ["..."],
 "flags": {"is_new_customer_reportable": true, "is_active": true, "active_window_days": 90, "is_lapsed": false, "lapsed_window_days": 180},
 "notes": ["... CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed: ..."]}
```

`query_metrics(["map_at_12", "lift_vs_popularity_map"], "validation_window", domain="reco")` (one row per model, see the reco notes):

```json
{"domain": "reco", "period": {"period_type": "validation_window", "periods": ["2020-09-16..2020-09-22"]}, "breakdown": "(All)",
 "data": [{"period": "2020-09-16..2020-09-22", "breakdown": "(All)", "value": "(All)", "keys": {"model": "blend"},
           "metrics": {"map_at_12": 0.0247, "lift_vs_popularity_map": 1.0678}}, "..."]}
```

### Search tools (local RAG)

`search_knowledge`, `search_articles` and `similar_articles` read the two local indexes built by `uv run python -m rag.build_index`
(Parquet in `var/rag/`, or `FDP_RAG_DIR`; design and fusion in [../rag/README.md](../rag/README.md)). No SQL is built: query text only reaches
BM25 tokenisation and the local embedding model, and ids and filter values are validated (`article_id` digits only, filters matched against the
catalogue held in the index; an unknown value is refused with the closest valid ones). `k` is limited per tool (20 or 50) and by `FDP_MAX_ROWS`.
Not for numbers (use `query_metrics`), not for definitions of a known metric (`explain_metric` first).

Every result carries `index_status`: `status` (`ok`, `stale` when the sources changed since the build, `missing`), `backend` (`fastembed` or `none`
= BM25 only, when the model could not be loaded at build time), `built_at`, `count` and, when something is wrong, a `warning` that names the
rebuild command. A missing index returns empty `results` plus that warning, not an error.

`search_knowledge("net sales", 3, kind="rule")` (abbreviated):

```json
{"query": "net sales", "kind": "rule", "k": 3, "row_count": 3,
 "results": [{"id": "rule:BR01", "kind": "rule", "source": "semantic/business_rules.yml#BR01", "title": "BR01 Sales definition",
              "snippet": "Business rule BR01 Sales definition: Sales is gross sales in price index; net sales is not available ...", "score": 0.0492,
              "score_parts": {"bm25": 5.7, "bm25_rank": 1, "cosine": 0.69, "cosine_rank": 1, "phrase_rank": 1}}, "..."],
 "index_status": {"index": "business", "status": "ok", "backend": "fastembed", "model": "BAAI/bge-small-en-v1.5",
                  "built_at": "2026-12-07T03:37:23Z", "count": 559},
 "notes": ["Chunks are definitions and documents; cite `source`. For numbers use query_metrics."]}
```

`search_articles("wide-leg trousers", {"colour_group": "Black"}, 2)` (attributes only, no images, no description text):

```json
{"query": "wide-leg trousers", "filters": {"colour_group": ["Black"]}, "k": 2, "matching_articles": 160, "row_count": 2,
 "results": [{"article_id": "0399747002", "product_name": "Nova trousers", "product_type": "Trousers", "product_group": "Garment Lower body",
              "index_group": "Ladieswear", "garment_group": "Trousers", "department": "...", "colour_group": "Black",
              "perceived_colour": "Dark Black", "score": 0.0492, "score_parts": {"bm25": 7.1, "bm25_rank": 1, "cosine": 0.74, "cosine_rank": 1}}, "..."],
 "index_status": {"index": "products", "status": "ok", "backend": "fastembed", "count": 2000}}
```

`similar_articles("0399747002", 2)` returns `article` (the query article), `results` (same fields, `score` = cosine; BM25 text similarity when
`backend` is `none`) and `index_status`. An unknown id is refused: `article_id '0999999999' is not in the product catalogue (2000 articles). ...`.

### Customer tools: rules

- The customer id is the full 64-character hash (letters and digits, at most 64 characters). It is validated, then travels only as a bound
  parameter; every table and column name is a code constant. Output holds this customer's data only. An unknown id is refused with a list of
  what to check (full hash, exact copy, the served dataset); nothing is guessed and no list is substituted. Only the first 8 characters of an
  id appear in messages.
- `recommend_for_customer` reads `reco.reco_predictions` for the latest serving run in `reco.reco_runs` (kind `serving`), model `blend`, and joins
  `gold.dim_article` (product name, product type, product group, index group, colour group, department; no images, no free text). `k` is 1..12
  and also limited by `FDP_MAX_ROWS`. A customer who never purchased has no list (the note says so); a customer without usable history gets the
  age-band popularity list and the note says so.
- `get_customer_profile` uses `gold.dim_customer`, `gold.fact_visit` (visit = customer x day x channel, BR04) and `gold.fact_sales_line`. The
  windows come from the dbt vars through `load_dbt_vars`: active = a purchase in `(as_of - active_window_days, as_of]` (BR02), lapsed = last
  purchase on or before `as_of - lapsed_window_days` (BR09); `preferred_channel` uses the same band as the customer mart
  (`preferred_channel_both_min/max`); `is_new_customer_reportable` is BR03. A customer is neither active nor lapsed between the two windows.
  Channel fields carry the BR05 caveat while it is unconfirmed.
- Both tools are refused under a data scope (`FDP_SCOPE`): a scope cannot be applied to a single customer.

### Domain `reco` (no daily grain)

`reco` (offline recommendation quality: `map_at_12`, `recall_at_12`, `coverage`, `repurchase_share`, `customers_evaluated`,
`lift_vs_popularity_map`) has three marts instead of four: its `semantic/reco/metrics.yml` declares no `tables.daily`. The loader treats
`tables.daily` as optional (`Spec.has_daily`); `validate_spec` then forbids `daily_column` / `daily_only`, and `validate_db` skips the daily table.

- Periods are evaluation runs: `period_type` is `validation_window`, the label is `YYYY-MM-DD..YYYY-MM-DD`. `list_periods("reco", "validation_window")`
  lists them; `period_types` of `list_metrics` shows the types (read from the periods mart when the YAML does not declare `period_types`).
- Key dimension: in a domain without a daily mart a dimension with id `model` (or any dimension with `always_present: true`) is on every
  mart row and is never a total. `query_metrics` always returns one row per model (in `keys`), whatever the breakdown; `filters={"model": [...]}`
  restricts the models without needing a breakdown; `breakdown="model"` is the same as no breakdown. There is no cross-model total: compare rows.
  With `breakdown="age_band"` (or `activity_level`, `customer_type`) rows are model x segment. `periods` may be omitted: the latest run is used.
- Refused with an actionable message: `query_daily`, `get_trend`, `get_breakdown` ("reco has no daily grain", pointing to `query_metrics` with a
  `breakdown`) and `compare_periods`, `analyze_rca` (periods are evaluation runs, not comparable time periods). `get_question_tree("where_reco_underperforms")`
  still works: it is a single-run segmentation read with `query_metrics`.
- Question trees whose root metric is in a no-daily domain need no special validation: `validate_spec` only checks that metrics and branch
  dimensions exist somewhere in the semantic layer, which holds for `where_reco_underperforms`.
- A1 skips such a domain (its `latest_at` is the wall-clock time of a Python run, not a data date).

### Analysis tools: rules and algorithms

- `get_breakdown`: one dimension reads the period mart (any metric); two or more read the daily mart summed over the
  period's dates, only for additive metrics and ratios whose numerator and denominator are additive daily metrics.
  `visits`, `active_customers` and ratios with a channel-split part (`online_share`) are refused with the one-dimension
  alternative. Ratios are recomputed from summed parts, never averaged.
- `get_trend`: additive metrics (and ratios of additive parts) come from the daily mart; non-additive ones and
  period-only metrics come from the period mart and need grain `week` or `month` (`day` is refused). Edge buckets are
  flagged `partial_bucket`.
- `compare_periods`: change = p2 - p1. For additive metrics rows carry `contribution_pct` (adds up to 100%). For ratio metrics
  (e.g. `avg_item_price`, `online_share`) segment ratios do not add up, so when numerator and denominator are additive across
  the dimension the rows are ranked by mix-vs-rate `effect` (`rate_effect` + `mix_effect`; effects add up to the change of the
  ratio, `contribution_pct` = effect / total change); otherwise no shares are given. A segment missing in a period is
  `entering`/`leaving` (p1 or p2 null, effect is all mix), never a ratio of 0. If the segment denominators do not add up to
  the total row a note says so (`untied`).
- `get_breakdown`: `truncated` is true when a multi-dimension query hit the row cap (the rows kept are then not the top ones).
- `analyze_rca` (descriptive, never causal), all exact:
  1. *Additive*: contribution_i = change_i / total change, ranked; the sum and the `residual` are reported.
  2. *Ratio N/D* (D additive across the dimension): rate_i = w_i0 (r_i1 - r_i0), mix_i = (w_i1 - w_i0) r_i1 with
     w = D_i / D and r = N_i / D_i; rate_i + mix_i = w_i1 r_i1 - w_i0 r_i0, so the sum is exactly the change of the
     ratio. Dimensions with a non-additive part are skipped with the reason.
  3. *KPI split*: when the tree has `decompose` and the drivers multiply to the metric (checked numerically), the log-mean
     (LMDI) split contribution_k = L(S1, S0) ln(x_k1 / x_k0) adds up exactly to S1 - S0; a zero or negative driver is
     refused with a message. For `sales`: active_customers x visits_per_customer x items_per_visit x avg_item_price.
  4. *Drill-down* (additive metrics with a daily column): follows the tree branches in order, reports the top value and
     continues under it; stops when one value explains 80% or more of the change inside its scope, or at depth 3.
  Output: `total_change`, `branches`, `kpi_split`, `drilldown`, `stopped_because`, `caveats` (BR05 appears automatically
  when channels are involved), `data_through`. A data scope (`FDP_SCOPE`) refuses `analyze_rca`. `drilldown` levels say "top driver ... explains X% of the net change" and flag `segments_offset` (shares can exceed 100% when segments offset each other) and `untied_residual` (segments' change minus the total's); mix-vs-rate branches carry `untied_residual` and a `caveat` when the segments do not add up to the total row.
- Optional metric key `additive_across: [dimension ids]` (semantic YAML) declares dimensions across which a
  `non_additive` metric may be summed (e.g. visits across channel); without it a non-additive metric is never summed.

### Alerts

`list_alerts(as_of?, lookback_weeks=8)` is deterministic: `as_of` defaults to the data's `as_of_date`, and A5/A8/A9 scan the
last `lookback_weeks` complete ISO weeks before it. A5: a certified key metric (sales, units, visits, active_customers) fell
30% or more week over week (period mart `(All)` rows, exactly 30% alerts). A8: a daily sales or units total is at least 3
sample standard deviations from the trailing 28 days (at least 14 observations, a day without rows counts as 0, zero
variance gives no verdict; the 10 strongest are reported). A9: weekly online share moved more than 5 percentage points.
**De-duplication and domain-aware causes.** A5 and A8 scan the key metrics per (domain, metric) but report each business
metric once: the same metric id in several domains (sales and units exist in `sales` and `product`) collapses to one domain.
Rule: `sales` wins; otherwise the domain with the most dimensions; a tie goes to the alphabetically first domain. A5 scans
`KEY_METRICS` (sales, units, visits, active_customers) plus the per-domain extras in `ALERT_KEY_METRICS` at the top of
`alerts.py`; to add a metric, put its id under its domain there (e.g. `{"customer": ("new_customers",)}`; it must be a
certified period-mart metric). Metrics that exist in one domain only are always kept. `analyze_rca` picks, in order: an
explicit `tree`; a question tree whose `root_metric` is the metric and whose branch dimensions all exist in that domain;
else the domain's own daily-mart dimensions. It never uses a dimension the domain lacks, and says "no RCA dimensions
available for <domain>.<metric>" when none exist.

**Edge cases.** If `as_of` is later than the data, the A8 daily series is capped at the last day with data (days inside the
data with no rows still count as 0); alert evidence carries `series_end` and `series_capped_at_data_end`. A5/A9 read only
complete weeks that exist in the period mart, so they are unaffected. With a data scope active (`FDP_SCOPE` / `request_scope`)
A5, A8 and A9 report status `refused: data scope active` (they read totals across all segments); A1, A2 and A10 continue.
The thresholds (30%, z 3, 5 pp) are alert settings, module constants in `alerts.py`, not business rules.

Every A5/A8/A9 alert carries `cause` (top 3 drivers from `analyze_rca`) and `action`; each rule reports its own status.

**A10 (recommendation quality).** In the latest evaluation period of `gold.mart_reco_metrics_period` (highest `period_sort`), the overall rows
(`breakdown = '(All)'`) of the `blend` and `popularity` models are compared on `map_at_12`; A10 fires (severity `warning`) when the blend is strictly
below popularity (equal does not fire). The rule detail (`rules.A10`) always carries `run_id`, both scores, `fired` and `evidence`: the blend's segments
(age band, activity level, customer type) whose `lift_vs_popularity_map` is below 1, weakest first, informational even when A10 does not fire; a firing
alert repeats them as `evidence.weak_segments`. Status `no data` (with a reason) when the reco domain, the marts or the two overall rows are missing or
empty; `skipped` when `map_at_12` is not certified and certified-only mode is on (the same gate as A5/A9). A10 reads the latest run, so `as_of` does
not change it.

### Reading the marts (rules the tools enforce)

- Period mart: `breakdown = '(All)'` is the total row; `breakdown = '<dimension>'` is one row per value of that
  single dimension. Two dimensions at once are refused with advice to use `query_daily` (additive metrics only).
- Breakdown rows are never summed (distinct counts such as `active_customers` and `visits` do not add up).
- Ratios (average item price, online share, ...) are recomputed from the same row's parts; percent ratios are
  fractions plus a `display` string.
- `query_daily` refuses non-additive metrics, ratios and period-only metrics, and says which tool to use instead.
- Money is a price index, never a currency. There is no net sales (BR01).
- The channel mapping BR05 is assumed (`confirmed: false`): results involving `sales_channel`, `online_sales`,
  `store_sales`, `online_share` or `store_share` carry that caveat automatically in `notes`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `FDP_TARGET` | `sample` | `sample` uses `warehouse/db/fdp_sample.duckdb`, `full` uses `warehouse/db/fdp.duckdb` |
| `FDP_DUCKDB_PATH` | by target | Explicit database file (relative paths start at the repo root) |
| `FDP_REPO_ROOT` | found via `AGENTS.md` | Repository root |
| `FDP_SEMANTIC_DIR` | `<root>/semantic` | Alternative semantic folder (tests, experiments) |
| `FDP_MAX_ROWS` | `300` | Row cap per result (hard maximum 300) |
| `FDP_QUERY_TIMEOUT_S` | `30` | Query timeout; the query is interrupted |
| `FDP_REQUIRE_CERTIFIED` | `true` | Refuse `draft` metrics |
| `FDP_SCOPE` | unset | Demo scope, e.g. `sales_channel=Store` forces that filter |
| `FDP_RAG_DIR` | `var/rag` | Folder of the search indexes (`business.parquet`, `products.parquet`, `meta.json`) |
| `FDP_RAG_BACKEND` | unset | `none` forces BM25-only (no embedding model) when building or querying |

Variables can live in the repo's `.env` (loaded with python-dotenv; real environment variables win).

## Run and check

```bash
uv run python -m fdp_mcp.server --check        # PASS/WARN/FAIL list, exit 1 on any FAIL
uv run python -m fdp_mcp.server --list-tools   # the twenty tool names
uv run python -m fdp_mcp.server                # serve over stdio (clients start it for you)
```

`--check` runs: YAML loads; `validate_spec` (required keys, ratios reference existing base metrics, additivity,
no currency symbols, unique dimension columns, question trees, rule and glossary references); `validate_db` (every
mart exists and holds every metric, daily metric and dimension column; `daily_only` metrics and dimensions with
`in_daily_mart: false` are skipped where they do not belong); every `depends_on` column has a definition in
`warehouse/dbt/target/manifest.json`; rule values equal the dbt vars. Draft metrics and unconfirmed rules are warnings, not
failures. Planned-domain metrics named in rules and the glossary are warnings too.

## Register in a client

Claude Code: the repo root `.mcp.json` registers the server as `fdp`; start Claude Code from the repo root and the
tools appear as `mcp__fdp__*`.

Claude Desktop (`claude_desktop_config.json`): use absolute paths because Desktop does not start in the repo.

```json
{
  "mcpServers": {
    "fdp": {
      "command": "uv",
      "args": ["run", "--directory", "C:\\path\\to\\fashion-data-ai-platform", "python", "-m", "fdp_mcp.server"],
      "env": {"FDP_TARGET": "sample"}
    }
  }
}
```

Never run `dbt build` while a client holds the database: DuckDB has one writer (the server opens it read-only, but
a build needs exclusive access).

## Safety design

- Read-only: DuckDB opened with `read_only=True`; no tool writes.
- No client SQL: identifiers come only from the validated YAML (and are quoted again at build time); every value is a
  bound `?` parameter; dimension values are checked against the declared values.
- Row cap (300) with a `truncated` flag, query timeout (`connection.interrupt()`), aggregate results only.
- Certified-only by default; draft metrics are labelled when allowed.
- Optional scope (`scope.py`) forces filters and refuses everything else.
- Tools read definitions from the dbt manifest and return no data rows from `describe_*`.

## Adding a tool

Follow the skill `.claude/skills/build-mcp-tool/SKILL.md`: contract, pure builder in `sql_builders.py`, unit tests with
the fake spec in `tests/conftest.py`, wiring in `tools.py` and `server.py`, `--check`, one integration call, and the
docs/design.md section 8 table.

## Tests

```bash
uv run pytest tests/unit -q
FDP_DUCKDB_PATH=warehouse/db/fdp_sample.duckdb uv run pytest tests/integration -q -m integration
```

Unit tests of the RCA maths (hand-computed fixtures, exactness proofs) are in `tests/unit/test_mcp_rca.py`; the analysis tools and
A5/A8/A9 on a two-week synthetic warehouse are in `tests/unit/test_mcp_analysis.py`; the sample-data scenario with
independent SQL on the silver tables is in `tests/integration/test_mcp_analysis_sample.py`.

`tests/unit/test_rag.py` (chunking, RRF maths, tie order, incremental rebuild, BM25-only fallback, filter validation, injection-like queries) and
`tests/integration/test_rag_sample.py` (index built into a tmp dir, relevance checks, stdio call of the search tools) cover the search tools.

The integration module also starts the server as a subprocess, lists the 20 tools and calls `get_data_status`.
`tests/unit/test_mcp_reco.py` covers the customer tools (validation, SQL builders and binding, unknown customer, `k` bounds, thresholds from the dbt
vars), A10 on synthetic series and the no-daily-grain domain on a synthetic spec; `tests/integration/test_mcp_reco_sample.py` compares the tools with
independent SQL on the sample warehouse (customer ids are never printed, only their first 8 characters).

## Prompts

`prompts.py` turns each analysis skill (`.claude/skills/analysis-*/SKILL.md`, docs/design.md 13.3) into an MCP prompt, so Claude
Desktop and Claude Code run the same packaged workflow. `discover_analysis_skills(root)` reads the skill name,
description and the `## Inputs` list (`- name: description`); `register_prompts(server)` registers one prompt per skill
on the `MCPServer` (`server.prompt()`):

- prompt name = skill name with `-` replaced by `_` (`analysis-why-sales-changed` -> `analysis_why_sales_changed`);
- arguments = the skill's inputs plus `focus` (free text), all optional strings;
- prompt text = the skill with the supplied inputs filled in at the top (missing ones say "not supplied"); an input value
  is collapsed to ONE line (newlines and runs of whitespace become a space) and capped (200 characters, `focus` 500), so
  a value can never start a new heading or list item in the prompt;
- two skills that map to the same prompt name (`analysis-a-b` and `analysis_a_b`) raise `PromptNameCollision` at
  registration; a malformed `SKILL.md` (bad YAML front matter, unreadable file) is skipped with a warning on stderr and
  never stops the server from starting.

## Reports (review desk)

`reports.py` is the backend of the review desk (docs/design.md 13.4; contract in [docs/reports/README.md](../docs/reports/README.md)).
Reports are markdown files with YAML front matter whose `evidence` list names tool calls; the body cites every number
as `37.2% [E1]`.

```bash
uv run python -m fdp_mcp.reports check docs/reports/<file>.md      # or: check --all   (exit 1 when a pre-check fails)
uv run python -m fdp_mcp.reports list
uv run python -m fdp_mcp.reports review docs/reports/<file>.md --reviewer "Your Name" [--publish]
```

Pre-checks (`precheck(path, rerun=True)`):

- front matter keys and `status` values; a `reviewed`/`published` report needs a human `reviewer`, `reviewed_at` and a
  `content_hash` equal to the current body + evidence (editing after review fails with 'content changed after review');
- every `[E#]` exists and every evidence id is cited;
- THE NUMBER RULE: every non-exempt number of a sentence, list item, table row, heading, blockquote, comment, link, code
  block or the front matter `title` / `question` must equal (after `scale` and display rounding) the `value` of an
  evidence id cited in THAT unit; one id may cover several numbers only if each equals a cited value. Both numbers of a
  range (`10-12`) are checked; spelled-out numbers (`thirty-seven percent`, `two hundred`) are refused; a glued prefix
  (`N4000`, `approx.4000`) is still a number. Exempt are exact labels only: ISO weeks, months, dates; `BR05`, `Q12`, `E1`,
  `W10`, `A5`, `p1`/`p2`; the real age bands (`<25`, `25-34`, `35-44`, `45-54`, `55+`); `top 1/5/10`; `100%` only next
  to `(All)`; `MAP@12`, `MAP at 12`, `k=12`; `1 = Store`, `2 = Online`; `step/branch/level/part N` only at the start of a
  list item; a year (1900-2099, no thousands separator) unless a unit word (customers, units, items, visits, sales, `%`,
  ...) follows within two words; digits glued to an identifier inside a code span (`top5_items`). Fenced code is checked
  too (a report may opt out with `exempt_code_blocks: true`; the checker warns) and an unclosed fence is an error;
- evidence entries: `tool` is an fdp_mcp tool, `args` only keys that tool accepts (never `require_certified`/`ctx`),
  `value` numeric, `path` resolves to a numeric leaf, `scale` one of 1, 100, 0.01, 1000, `tolerance` an ABSOLUTE number
  >= 0 and at most max(1e-6, 1% of |value|) (default 1e-6); the call is re-executed (`path` resolved with the shared
  `paths.py` resolver) and must equal `value` within `tolerance`; `display` must appear in a sentence citing it;
  `data_through` must equal the tools';
- warning only: 'evidence does not mention <metric>' when a sentence names a catalog metric that its cited evidence
  `args`/`path` never mention;
- the body must say the sample data is `synthetic` (target `sample`); channel evidence needs the BR05 caveat.

Cannot be checked mechanically (a person must read): that the sentence's wording matches what the number means (a true
number with a wrong label), that the cited path is the right quantity for the claim, and causal wording.

`review` is a human action: `set_status` is not an MCP tool. It allows only draft -> reviewed -> published, refuses
empty names, names under 2 characters or without a letter, tool or model names as a whole word (`claude`, `gpt`,
`gemini`, `copilot`, `llm`, `bot`, `agent`, `assistant`, `ai`, ...) and the report's own author, writes `reviewer`,
`reviewed_at` (kept when publishing), a SHA-256 `content_hash` of body + evidence (and `published_at`). Publishing
requires the pre-check to pass WITH the evidence re-run (`--publish --no-rerun` is refused).

What the control guarantees: an agent that only has the MCP tools cannot change a status; any edit of the body or
evidence after the review is detected by the pre-check (a tripwire against accidental and silent changes); a publish
needs a fresh passing re-run. What it does NOT guarantee: it does not authenticate anyone. An agent or a person with
file access can edit the file, type a human-looking name and recompute the hash by hand; the name filter is a list, not
an identity check. The real control is that a person reads the report and git shows who committed the status change.
