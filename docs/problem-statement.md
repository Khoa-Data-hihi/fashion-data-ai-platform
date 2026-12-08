# Problem statement

Owner: `business-analyst`. Design source of truth: [design §1](design.md#1-problem-statement). Status: draft, written before any data was loaded, so this file contains no numbers from the warehouse.

## 1. Context

H&M sells fashion through physical stores and online. The public Kaggle competition "H&M Personalized Fashion Recommendations" releases about two years of purchase history: approximately 31.8M transaction lines from 2018-09-20 to 2020-09-22, approximately 1.37M customers and approximately 105k articles. The window includes the COVID-19 store closures of spring 2020, so "why did it move?" questions are unusually interesting.

## 2. The business problem

Commercial teams ask the same questions again and again: what happened, why, who are the customers, what sells, what next. Each analyst answers them with slightly different definitions (is "active" 30 or 90 days? is "sales" net of discounts?), so numbers disagree and nobody can check them.

**Goal:** one governed metric layer that people (portal), AI agents (MCP, Ask AI) and reports all query, so every answer uses the same definitions, cites its period and `data_through`, and states what the data cannot answer.

## 3. The provider's question

> Which articles will each customer buy in the next 7 days? Predict 12 articles per customer, scored with MAP@12.

The platform mirrors it: train to 2020-09-15, validate on 2020-09-16 to 2020-09-22 (docs/design.md §10).

## 4. KPI tree (v1)

```
Sales        = Active customers x Visits per customer x Items per visit x Avg item price
Visit        = one customer on one day in one channel (no basket or receipt id exists)
Online share = Online sales / Sales
```

Sales is gross sales in **price index** (BR01). A change in sales is explained first by which factor moved, then by where (channel, index group, garment group, age band). See `semantic/question_trees/`.

## 5. Data limits (stated honestly)

| Limit | Consequence |
|---|---|
| No discounts or returns | **Net sales do not exist.** Only gross sales (BR01). |
| `price` is a scaled index | Reported as "price index", never currency. Compare relative changes only. |
| No web, session or funnel data | No conversion rate, traffic or bounce. A purchase-journey funnel (1st, 2nd, 3rd purchase) is the honest substitute. |
| No region (`postal_code` is hashed) | No regional analysis. Use channel, product hierarchy and customer segment. |
| No randomised experiments | No causal effects. Only observational comparisons, labelled "not a randomised test". |
| Channel codes undocumented | Assumed 1 = Store, 2 = Online (BR05), **pending confirmation in Phase 0** with the spring 2020 check. |
| No basket id | Visit = customer x day x channel (BR04). Items per visit is an approximation. |
| Window starts 2018-09-20 | "New customer" reported from 2019-03 only (BR03); early articles excluded from lifecycle metrics (BR08). |
| Identical rows are real units | Never deduplicate. |

## 6. Who uses the platform

| User | Uses it to |
|---|---|
| Commercial / category analyst | Track sales, assortment and customers; explain movements via question trees. |
| CRM / marketing lead | Understand segments (club, age band, single vs omnichannel), retention. |
| Data/AI agent (Claude Desktop, Claude Code, Ask AI) | Answer questions through certified metrics only. |
| Reviewer | Approve draft reports in the Review desk. |
| Hiring manager / reader of this repo | See governed semantics, RCA, evals and agentic workflow end to end. |

## 7. Question bank

`answerable`: yes = answerable from governed metrics; partly = answerable with a stated caveat or proxy; no = the answer declines the question or reframes it. Metric ids come from docs/design.md §6, or are marked NEW (see the last section). Domains: sales, customer, product, reco.

### 7.1 What happened

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q01 | What were sales, units and active customers by ISO week, by index group? | sales, units, active_customers / `get_trend` | sales | yes |
| Q02 | How did average item price (index) move by garment group over the last 8 weeks? | avg_item_price / `get_trend` | sales | yes |
| Q03 | What is the Store vs Online split of sales for a given month? | online_share, store_sales (NEW), online_sales (NEW) / `get_breakdown` | sales | partly: depends on the channel mapping being confirmed (BR05) |

### 7.2 Why did it move

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q04 | Why did sales change between two periods (e.g. 2020-W10 vs 2020-W14)? | sales / `analyze_rca`, tree `why_sales_changed` | sales | yes |
| Q05 | Did spring 2020 sales fall because fewer customers bought, bought less often, or baskets shrank? | active_customers, visits_per_customer (NEW), items_per_visit / `analyze_rca` | sales | partly: "basket" is the approximated visit (BR04) |
| Q06 | Why did active customers change? | active_customers / tree `why_active_customers_changed` | sales | yes |
| Q07 | Why did online share jump? How much moved from stores to online? | online_share / tree `why_online_share_changed` | sales | partly: mix-vs-rate split only; channel mapping unconfirmed |
| Q08 | Which garment groups drove the spring 2020 change? | sales / `get_breakdown`, `analyze_rca` | sales | yes |

### 7.3 Who are our customers

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q09 | How many new vs returning customers per month? | new_customers, returning_customers | customer | partly: new customers only from 2019-03 (BR03) |
| Q10 | What is the repeat rate, and how does it differ for club members? | repeat_rate / `query_metrics` by club_member_status | customer | yes |
| Q11 | How does retention at week 4 and 12 compare across cohorts? | cohort_retention_w4, cohort_retention_w12 | customer | partly: early cohorts unreliable (BR03) |
| Q12 | What share of customers buy in one channel vs both? | omnichannel_share | customer | partly: channel mapping unconfirmed |

### 7.4 What sells

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q13 | How concentrated are sales: what share comes from the top 1% of articles? | top1pct_concentration | product | yes |
| Q14 | What does the sales curve of a new article look like in its first N weeks? | sales_first_n_weeks | product | partly: launch = first sale in data; first 8 weeks excluded (BR08) |
| Q15 | Which colours trend up this season? | sales / `get_trend` by colour_group | product | yes |
| Q16 | Find black wide-leg trousers for women. | `search_articles` | product | yes: text search, not a metric |

### 7.5 What next

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q17 | What 12 articles should we recommend to this customer, and why? | `recommend_for_customer` | reco | yes: reason = producing baseline |
| Q18 | How good are recommendations for customers under 25 vs the popularity baseline? | map_at_12, recall_at_12 by age_band | reco | yes |
| Q19 | What will sales be next quarter? | forecast (backlog) | sales | no: forecasting is a backlog item; no forecast metric exists yet |

### 7.6 Meaning and definitions

| id | Question | Metric / tool | Domain | answerable |
|---|---|---|---|---|
| Q20 | What counts as an active customer? | `get_business_rules`, `explain_metric` (BR02) | customer | yes |
| Q21 | What is a "visit" and why not "orders"? | `get_business_rules` (BR04), glossary | sales | yes |
| Q22 | Online share jumped. What should I check? | playbook via `search_knowledge` | sales | yes |

### 7.7 Out of scope (decline or reframe)

| id | Question | Reframe offered | Domain | answerable |
|---|---|---|---|---|
| Q23 | What was net sales after discounts? | No discount or return fields (BR01). Offer gross sales in price index. | sales | no: data absent |
| Q24 | What is the web conversion rate? | No web or session events. Offer the purchase-journey funnel (1st to 2nd purchase). | customer | no: data absent |
| Q25 | Which region sells most? | `postal_code` is hashed; no region. Offer channel, index group, age band. | sales | no: data absent |
| Q26 | Did the fashion newsletter cause higher spend? | No randomised test. Offer an observational comparison, labelled "not causal". | customer | no: causal claim impossible |
| Q27 | What was sales in euros? | Price is a scaled index. Offer price-index values and relative changes. | sales | no: currency unknown |

Counts: yes 14, partly 7, no 6 (27 questions).

## 8. Metrics requested from semantic-steward

| New metric id | Domain | Definition | Needed for |
|---|---|---|---|
| `visits_per_customer` | sales | visits / active_customers (ratio) | KPI tree, Q05 |
| `store_sales` | sales | SUM(price) where channel = Store | online-share tree, Q03 |
| `online_sales` | sales | SUM(price) where channel = Online (docs/design.md §7.2 already names it as numerator) | online-share tree, Q03 |
| `forecast_sales` | sales | Backlog; not requested for v1 | Q19 |

Other ids used (`units`, `visits`, `avg_item_price`, `items_per_visit`, `sales_per_customer`, `new_customers`, `returning_customers`, `repeat_rate`, `cohort_retention_w4`, `cohort_retention_w12`, `omnichannel_share`, `top1pct_concentration`, `sales_first_n_weeks`, `map_at_12`, `recall_at_12`) are docs/design.md §6 metrics; steward to confirm final spellings in Phase 0.
