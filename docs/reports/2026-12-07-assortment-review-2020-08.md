---
title: "Assortment review: concentration of sales in the top-percentile articles, 2020-08 versus 2020-07"
question: "Did sales become more or less concentrated in a few articles in 2020-08 than in 2020-07, and is the range shrinking?"
skill: analysis-assortment-review
created: 2026-12-07
data_through: 2020-09-22
generated_by: analysis workflow (analysis-assortment-review)
status: draft
reviewer: null
evidence:
  - id: E1
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-07].metrics.top1pct_concentration"
    value: 0.13267717
    display: "13.3%"
    scale: 100
    tolerance: 0.0005
  - id: E2
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-08].metrics.top1pct_concentration"
    value: 0.12565629
    display: "12.6%"
    scale: 100
    tolerance: 0.0005
  - id: E3
    tool: analyze_rca
    args: {"metric": "top1pct_concentration", "period_type": "month", "p1": "2020-07", "p2": "2020-08", "domain": "product"}
    path: "total_change.change_points"
    value: -0.7
    display: "-0.7"
  - id: E4
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-07].metrics.sales"
    value: 272.4283
    display: "272.4"
    tolerance: 0.05
  - id: E5
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-08].metrics.sales"
    value: 296.1003
    display: "296.1"
    tolerance: 0.05
  - id: E6
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-07].metrics.articles_sold"
    value: 1457
  - id: E7
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-08].metrics.articles_sold"
    value: 1534
  - id: E8
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-07].metrics.new_articles"
    value: 24
  - id: E9
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-08].metrics.new_articles"
    value: 9
  - id: E10
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-07].metrics.avg_sales_per_article"
    value: 0.18697893
    display: "0.187"
    tolerance: 0.0005
  - id: E11
    tool: query_metrics
    args: {"metrics": ["sales", "articles_sold", "new_articles", "top1pct_concentration", "avg_sales_per_article"], "period_type": "month", "periods": ["2020-07", "2020-08"], "domain": "product"}
    path: "data[period=2020-08].metrics.avg_sales_per_article"
    value: 0.19302496
    display: "0.193"
    tolerance: 0.0005
  - id: E12
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-07", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Ladieswear].value"
    value: 0.18238828
    display: "18.2%"
    scale: 100
    tolerance: 0.0005
  - id: E13
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-08", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Ladieswear].value"
    value: 0.16050641
    display: "16.1%"
    scale: 100
    tolerance: 0.0005
  - id: E14
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-07", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Menswear].value"
    value: 0.07933019
    display: "7.9%"
    scale: 100
    tolerance: 0.0005
  - id: E15
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-08", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Menswear].value"
    value: 0.11795121
    display: "11.8%"
    scale: 100
    tolerance: 0.0005
  - id: E16
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-07", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Sport].value"
    value: 0.08823195
    display: "8.8%"
    scale: 100
    tolerance: 0.0005
  - id: E17
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-08", "dims": ["index_group"], "domain": "product"}
    path: "data[values.index_group=Sport].value"
    value: 0.07779516
    display: "7.8%"
    scale: 100
    tolerance: 0.0005
  - id: E18
    tool: get_breakdown
    args: {"metric": "top1pct_concentration", "period_type": "month", "period": "2020-08", "dims": ["index_group"], "domain": "product"}
    path: "total"
    value: 0.12565629
    display: "12.6%"
    scale: 100
    tolerance: 0.0005
---

# Assortment review: concentration of sales in the top-percentile articles, 2020-08 versus 2020-07

## Summary
- The share of sales made by the top-percentile articles (`top1pct_concentration`, BR12) went from 13.3% [E1] in 2020-07 to 12.6% [E2] in 2020-08, a move of -0.7 pp [E3]: sales became slightly less concentrated.
- Total gross sales (price index) rose from 272.4 [E4] to 296.1 [E5], and the range that sold grew: articles sold went from 1457 [E6] to 1534 [E7].
- New articles (first sale in the month, launch-censored by BR08) went from 24 [E8] to 9 [E9], so new launches did not drive the extra range. Average sales per article went from 0.187 [E10] to 0.193 [E11].
- By index group (question tree `why_assortment_concentration_changed`, first branch): Ladieswear concentration went from 18.2% [E12] to 16.1% [E13]; Menswear from 7.9% [E14] to 11.8% [E15]; Sport from 8.8% [E16] to 7.8% [E17]. The total read from the breakdown of 2020-08 is 12.6% [E18], the same as the tile.
- `analyze_rca` skips the segment split for this rank-based ratio, so no "explains share" is claimed; segment values are compared as rates.
- Caveat: synthetic sample: validates tooling, not H&M facts.

## Evidence index
| id | what | tool |
|---|---|---|
| E1 to E3 | concentration and its move | `query_metrics`, `analyze_rca` |
| E4 to E11 | sales, breadth, new articles, sales per article | `query_metrics` |
| E12 to E18 | concentration by index group and the total check | `get_breakdown` |

## Drivers
1. Breadth: more articles sold while the share of the top-percentile share fell means the extra sales were spread across a wider range.
2. Segments: each index group has its own top percentile, so Ladieswear is the most concentrated group in both months; its value is a rate, not a part of the total.
3. Hypothesis (not a finding): a seasonal shift towards a broader range in summer; no stock or promotion data can test it.

## Caveats
- Concentration is rank-based: segment values are never summed or averaged (non-additive).
- The sample holds a subset of the catalogue, so the level of concentration depends on its size; trust the direction of the move, not the level.
- No stock, margin, markdown or promotion data; supply effects cannot be separated from demand.
- Caveat: sales are gross, in price index, not currency; net sales do not exist (BR01).
- Long-tail and lifecycle curves are not available through a tool: `lifecycle` is not a queryable dimension.
- Caveat: synthetic sample: validates tooling, not H&M facts.
- Data through 2020-09-22; both months are complete.

## Next questions
- Compare 2020-08 with 2019-08 to separate seasonality from a trend.
- Which garment groups hold the extra range (second branch of the tree, `get_breakdown` by `garment_group`)?
- A segment-level additive helper for concentration would allow a share-of-change statement (ask `semantic-steward`).
