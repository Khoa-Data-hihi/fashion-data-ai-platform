# evals/

Golden questions check that the platform answers business questions correctly, not just that code runs.
Design: root README sections 11 and 14.6. Rules for agents: [AGENTS.md](AGENTS.md).

## Structure
```
evals/
├── sales/golden_questions.yml        implemented (89 questions on the sample)
├── customer/golden_questions.yml     implemented (52 questions: every metric x LTD, week, month, 4 dimensions, daily)
├── product/golden_questions.yml      implemented (45 questions: every metric x LTD, week, month, 5 dimensions, daily, top-1% ties)
├── analytics/golden_questions.yml    implemented (46 questions: get_breakdown, get_trend, compare_periods, analyze_rca,
│                                     get_question_tree, list_alerts, describe_table, list_metrics, refusals)
├── reco/golden_questions.yml         implemented (42 questions: 5 models x 4 breakdowns re-derived from silver, mart-vs-reco_eval consistency,
│                                     ranges / identities, refusals for daily, trend, breakdown, compare, RCA, explain_metric, draft gate)
├── reco/fragments.yml                SQL fragments (`<<name>>`) that re-derive the offline evaluation from silver
├── reco_tools/golden_questions.yml   implemented (39 questions: recommend_for_customer, get_customer_profile, alert A10)
├── search/golden_questions.yml       implemented (63 questions: search_knowledge, search_articles, similar_articles; mostly PROPERTY checks)
├── skills/<analysis-skill>/golden_run.yml   implemented (6 files, 5 key numbers each; runner tests/integration/test_skill_golden_runs.py)
├── ask_ai/qa_set.yml                 implemented (44 questions); only scored with ANTHROPIC_API_KEY, NEVER run against the real API yet
└── run_ask_ai_eval.py                implemented; manual run, prints `skipped: no API key` and exits 0 without a key
```
Runner: `tests/integration/test_golden_questions.py` (one pytest id per question, `domain::id`; every
`evals/*/golden_questions.yml` is discovered, so a new domain folder needs no runner change). Gate:
`tests/integration/test_certified_gate.py`. Mutation proofs: `tests/integration/test_mutation_proofs.py`.
Problem-statement coverage: `tests/integration/test_problem_statement_coverage.py` (no id is allow-listed any more: Q16 and Q22 are covered by the
search goldens). Tool inventory: `tests/integration/test_tool_inventory.py` (server tools == docs/design.md section 8 `implemented` == tools used by a golden question).

## Golden question format (implemented)
File = `questions:` list. Fields:

| Field | Meaning |
|---|---|
| `id` | Stable id, `gq_<metric or family>_<scenario>` |
| `question` | The business question |
| `tool` | MCP tool function called directly with `require_certified=False` (query tools only) |
| `args` | Tool arguments (`domain: sales` included) |
| `check_sql` | DuckDB SQL over the **silver** tables only (never marts or facts). Columns that are not metric ids are the row key (`period`, `value` for `query_metrics`; `period_start` plus group-by dimensions for `query_daily`); columns named after a metric id hold the expected number |
| `tolerance` | Relative tolerance for float sums and ratios (default 1e-9). Integer counts are exact. The tool's own output rounding (sums 4 decimals, ratios 8 decimals) is allowed on top |
| `covers` | Optional list of problem-statement ids (`[Q01, Q13]`) this question tests; `test_problem_statement_coverage.py` needs one for every `answerable: yes` question |
| `setup` | Optional `{draft: ["sales.sales"]}`: the runner forces those metrics to `draft` in a TEMP copy of `semantic/` and requires certification (refusal cases; put `require_certified: true` in `args`) |
| `non_additive` | Optional `{total_sql}`: the runner repeats the call without `breakdown`, checks the total row against `total_sql` and asserts total < sum of the breakdown rows |
| `expect` | Shape and fact checks, alone or next to `check_sql` (see below) |
| `targets` | `[sample, full]`; a question runs only on a listed target |
| `notes` | Why the case exists |

`expect` keys: `keys` (present at top level), `equals` (path equals a constant), `length` (path -> list length),
`contains` / `not_contains` (substring in a string, or in any item of a list), `any` (list item matching a dict),
`sql_equals` (path equals a scalar SQL result; value is the SQL or `{sql, abs, rel}` to allow the tool's output rounding),
`sum_vs` (list of `{sum: [paths], op: eq|ne|lt|le|gt|ge, sql: ... | vs: [paths], abs}`: the sum of the numbers at the paths against a
SQL scalar or against other paths; used for identities such as new + unreported + returning = active, and for non-additivity),
`table` (list of `{path, key, columns, sql, subset?}`: the rows of a list in the tool output, keyed by `key` {sql column: item path},
must equal the rows of the SQL; `columns` {sql column: item path or `{path, abs, rel}`}; `subset: true` for top-N lists),
`raises` (tool must refuse with that text, for example net sales).

### Path syntax (tool output)
Used by `equals`, `length`, `contains`, `any`, `sql_equals`, `sum_vs` and `table`:

| Form | Meaning | Example |
|---|---|---|
| `a.b` | dictionary keys (a key may hold `(All)`) | `summary.(All).largest_change.from` |
| `a[0]`, `a[-1]` | list index | `branches[0].top_drivers[0].explains_pct` |
| `a[key=value]` | first list item whose `key` equals the text | `data[source=transactions].row_count` |
| `a[k1=v1,k2.sub=v2]` | first item matching all conditions; dotted keys reach into the item | `alerts[rule=A5,evidence.domain=sales,evidence.metric=sales].evidence.change_pct` |
| `a[*].b` | list of `b` over every item (summed by `sum_vs`) | `kpi_split.drivers[*].contribution` |

### SQL placeholders
Rule values are never typed into SQL. Placeholders such as `{active_window_days}`, `{lapsed_window_days}`,
`{min_visits_for_repeat}`, `{new_customer_start_date}`, `{preferred_channel_both_min}`, `{preferred_channel_both_max}`,
`{top_articles_share}`, `{launch_warmup_weeks}`, `{data_start_date}`, `{as_of_date}` are filled by the runner from the `vars:` of
`warehouse/dbt/dbt_project.yml` (check_sql and every SQL inside `expect`). A unit-style test fails on an unknown placeholder and on a literal
`90`, `180`, `0.01`, `0.4` or `0.6` in customer and product SQL.

Domain-specific rules for the customer and product files: one row per (period, dimension value); weeks come from
`date_trunc('week', t_dat)`; windows are `(period_end - N, period_end]`; a visit is customer x day x channel (BR04); the top 1% ranks
articles by sales desc, `article_id` asc and takes `max(1, ceil(share x articles_sold))`; `preferred_channel` uses the whole history (BR11).
Window and threshold semantics are proved with sensitivity questions: the tool equals the documented SQL AND differs from the off-by-one
variant (`op: ne`), so a boundary slip cannot pass.

Analytics file: the five analysis tools and `list_alerts` are checked with `expect.table` / `sql_equals` / `sum_vs` against SQL on silver
(additive contribution shares sum to 1, mix + rate = change of a ratio, the four LMDI contributions sum to the total change, alerts
recomputed week by week). Alerts are evaluated with `as_of`, never with today's date.

Rules: expected values are computed at test time, never stored; no raw H&M rows; weeks are ISO weeks
(`date_trunc('week', ...)`); closure window = 2020-W12..W20; a new metric or tool needs at least one question.

## Phase 5: reco and customer-level tools
`evals/reco/` and `evals/reco_tools/` use the same format plus these runner features (`tests/integration/test_golden_questions.py`):

| Feature | Meaning |
|---|---|
| `<<name>>` | A SQL fragment from `evals/*/fragments.yml` (`fragments: {name: text}`), expanded when the questions are loaded; fragments may nest. `evals/reco/fragments.yml` holds CTE lists and `stack_*` chains that re-derive the evaluation |
| reco placeholders | `{reco_cutoff}`, `{reco_val_start}`, `{reco_val_end}`, `{reco_k}` and `{<section>_<key>}` of `reco/config.yml` (`{popularity_window_days}`, `{repurchase_half_life_days}`, `{blend_weights_repurchase}`, `{bought_together_pair_window_days}`, `{activity_frequency_window_days}` ...). dbt vars win on a name clash |
| `pick: {name: sql}` | A customer chosen by SQL at test time (silver only, `ORDER BY md5(customer_id) LIMIT 1`), used as `{pick_<name>}` in args, SQL and expectations. A failing assertion shows only the first 8 characters of an id |
| `expect.sql_true` | List of SQL scalars that must each be `true` (invariants) |
| `expect.in_range` | List of `{path, min, max}`: every non-null number at the path lies in the range |
| `expect.only_hash_ids` | The answer contains no 64-character customer id other than the listed ones (privacy) |
| `tool` | Also resolves the `fdp_mcp.customers` tools (`recommend_for_customer`, `get_customer_profile`) |
| `keys` of a tool row | The row key of `query_metrics` rows now also includes the `keys` dimensions (`model` in the reco domain) |

Labels in `notes` (be honest about what a question proves): **INDEPENDENT** = the expected number is re-derived from `silver.*` only
(the reco evaluation is re-implemented in SQL from the documented rules: train <= cutoff, validation window, AP@12 per customer, coverage over
`silver.articles`, repurchase share against silver history; the five models are re-implemented from `reco/README.md` and `reco/config.yml`,
not from `reco/*.py`); **CONSISTENCY** = compared with stored tables (`reco.reco_eval`, `reco.reco_predictions`) or with the answer itself,
which proves carriage and structure, not correctness. On the sample, all five models x four breakdown grids (20 questions) are INDEPENDENT
for all six measures, including `bought_together` and `blend`. The serving list (`reco.reco_predictions`) is CONSISTENCY only: it is produced by
the same engine on a later cutoff and cannot be recomputed cheaply; its attributes and the profile numbers are INDEPENDENT (silver). Questions for the
`bought_together` and `blend` models run on the sample only (`targets: [sample]`): their SQL has a 90-day self-join and was not tried on the full data.
Reco measures are rounded to 4 decimals by the tool, so the check allows 5e-5 absolute error; counts are exact.
Mutation proofs (`tests/integration/test_mutation_proofs.py`): reco `map_at_12` read from `recall_at_12` fails 29 questions (the 20 grid questions,
the 4 mart-vs-reco_eval questions and the 5 A10 questions); a profile whose `lines` is off by one fails 3 profile questions.

## Phase 6: search goldens, skill golden runs, Ask AI QA set

### Search goldens (`evals/search/golden_questions.yml`, 63 questions)
Same file format; the tools `search_knowledge`, `search_articles` and `similar_articles` are called directly (no `ctx`). They read the RAG
indexes of `var/rag/` (or `FDP_RAG_DIR`) and silver for the independent checks; a question is skipped when the index is not built. Retrieval
quality is NOT an exact value, so every question starts its `notes` with a label:
**PROPERTY** = a bound on retrieval quality (a known item in the top k, rank at most n, precision above a floor or above chance); **EXACT** = a
filter, bound, refusal or shape that must hold on every run. Ranking is deterministic for a given index, but a model or index change can move
PROPERTY results: that is a signal to look at, not an automatic bug. A question that fails under the BM25-only fallback (no embeddings) is meant to.
Extra `expect` keys (runner: `run_retrieval_expect`):

| Key | Meaning |
|---|---|
| `top_k_contains` | `[{path?, field?, k, any_of \| all_of: [ids], prefix?}]`: wanted ids (`prefix: true` for chunk ids with an anchor) within the first k results |
| `rank_of_at_most` | `[{path?, field?, value, max, prefix?}]`: 1-based rank of the first match is at most `max` |
| `all_equal` | `[{path, value}]`: every item at a `[*]` path equals the value (for example `results[*].index_group`) |
| `all_match` | `[{path, regex}]`: every item matches the regex (for example `results[*].article_id` is `\d{10}`) |
| `all_rows_match_filter` | `[{path?, key, sql, min_rows?}]`: every result's `key` is in the set returned by the silver SQL (filter correctness checked independently of the index) |
| `min_precision` | `[{path?, key, sql, k?, min_count? \| min? \| vs_chance?}]`: share of the first k results inside the silver SQL set: at least `min(min_count, size of the set)` rows, a fraction `min`, or `chance + margin` with chance = size of the set / count of `silver.articles` |

Coverage: definitions (`what does active customer mean`, `net sales`, `how is MAP@12 defined`, visit, repeat rate, new customers, price index, store closure),
the seven playbooks (`covers: [Q22]` for `online-share-jumped`), kind filters, k bounds, unknown kind, empty query, `index_status`, injection-like text;
article filters (one, two, a list, case-insensitive; Q16 `covers: [Q16]`), unknown filter value / key refused with valid values listed, no-match note, `article_id` as 10-character text;
`similar_articles` for six product groups (the input is never returned; the same-group share is at least 0.25 above chance computed on silver),
zero-padded ids, unknown and non-digit ids. Known weakness recorded as PROPERTY, not hidden: without the `index_group` filter, `black wide-leg trousers for women`
also returns Menswear and Baby/Children trousers (no gender attribute in the text index).
Mutation proofs (`tests/integration/test_search_mutation_proofs.py`, in-memory plugins, subprocess): filters ignored fails the filter goldens, `kind` ignored fails
the kind goldens and `rank 1` of BR01, `similar_articles` returning the input fails the exclusion goldens, unrelated neighbours fail all six same-group goldens.

### Skill golden runs (`evals/skills/<skill>/golden_run.yml`)
One file per `analysis-*` skill: `report` (the committed report under `docs/reports/`), `data_through`, `required_sections`, `required_text` (`synthetic`, and `BR05`
where the report carries channel numbers) and `key_numbers` (`tool`, `args`, `path`, `expected`, `abs_tolerance`, `evidence_id`). The expected numbers are the ones in the
skill's own `## Golden run` table (a test checks the two agree), never copied from the report. `tests/integration/test_skill_golden_runs.py` (EXACT, on the SYNTHETIC sample):
(a) `fdp_mcp.reports.precheck` of the report passes (all evidence re-executed); (b) each key number equals a fresh tool call (`fdp_mcp.paths.get_path`) within tolerance and the
report's evidence entry agrees; (c) sections, `data_through`, the synthetic caveat and `status: draft` hold. Mutation proofs run on TEMP copies of a report: a changed evidence
value, an uncited number, `status: reviewed` without a (human) reviewer, and a missing synthetic caveat each fail the pre-check. A strict xfail documents a defect: the pre-check
uses `tolerance` as a relative tolerance as well, so a +1.0 drift on a value with tolerance 0.05 is not detected there (the golden comparison does catch it).

### Ask AI QA set (`evals/ask_ai/qa_set.yml`, `evals/run_ask_ai_eval.py`)
> **This eval has NEVER been run against the real API in this repository (no `ANTHROPIC_API_KEY` was available).** What is tested: the deterministic scorer with fake
> answers (`tests/unit/test_ask_ai_eval.py`), every `check_tool` on the sample, and the whole pipeline with scripted fake askers
> (`tests/integration/test_ask_ai_qa_set.py`). No claim about the model's answer quality is made until a key is used.

44 questions: what 8, why 5, customer 6, product 5, reco 5, definition 7, out_of_scope 8. Fields: `expected_numbers` (each `{label, check_tool: {tool, args, path}}`; the value is
computed at eval time from the certified-only tool registry, never stored), `expected_texts` (same, for a date), `must_mention` (`a|b` = any of), `must_refuse`,
`must_not_mention`, `expect_tools_any`, `pick` (a customer chosen by SQL at run time, `{pick_customer}`). Scoring per question (all must hold): the expected numbers appear in the
answer within display rounding (x100 accepted for shares, sign ignored); mentions; refusal wording present for `must_refuse` and no forbidden text; one of the expected tools called
without error; **grounding**: every number in the answer appears in the tool outputs of that run (what the model saw) or in the question (ignored: integers 0..10, years, ids glued to letters
such as BR05 / 2020-W38; a number the model derived itself is flagged). Deterministic only: no LLM-as-judge in this version, so wording quality, tone and the reasoning are NOT scored.
**Pass bar: at least 85% of the questions.** Run: `uv run python evals/run_ask_ai_eval.py [--limit N] [--ids a,b] [--dry-run]`; without a key it prints `skipped: no API key` and exits 0 (a
skipped run is logged as skipped, never as passed); with a key it writes `var/evals/ask_ai_<date>.json` and exits 1 below the bar.

## Certification
A metric is `certified` in `semantic/<domain>/metrics.yml` only when every question whose `args.metrics` (or
`args.metric`) names it passes. Mark it with a comment `# certified <date> by golden questions <ids>`. Ownership: `qa-eval-engineer` flips the status after the questions pass; `semantic-steward` owns the file.
A failing or missing question leaves the metric `draft`. Phase 5 (2026-12-07): all six reco metrics are certified on the SYNTHETIC sample
(each has independent silver re-derivations for every model and breakdown); real H&M data has not been run, so the numbers still validate tooling only,
and the full-data run of `reco.evaluate` plus these goldens (`FDP_TARGET=full`) is the outstanding real-data verification. Phase 4 (2026-12-07): all 14 customer and all 8 product metrics are
certified; the questions that name a metric are those in any file whose `args.metrics` / `args.metric` lists it for that domain. The server serves certified metrics only
(`FDP_REQUIRE_CERTIFIED=true`); the tests bypass this with `require_certified=False`.

## Run
```bash
uv run pytest tests/integration -q -m integration                       # sample warehouse
FDP_DUCKDB_PATH=warehouse/db/fdp.duckdb FDP_TARGET=full uv run pytest tests/integration/test_golden_questions.py -q
```
Mutation proof: copy `semantic/` to a temp folder, change one metric's `column`, run with `FDP_SEMANTIC_DIR=<temp>`;
that metric's questions must fail. Never mutate the real files. `tests/integration/test_mutation_proofs.py` automates five cases
(customer metric column, customer dimension column, product metric column, product dimension column, and an in-memory plugin that
scales the additive RCA shares by 1.01); run it with `uv run pytest tests/integration/test_mutation_proofs.py -q` (about 45 s).
Reports go to `var/evals/` (gitignored); the summary goes into the build log.
