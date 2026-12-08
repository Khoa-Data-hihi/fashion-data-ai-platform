# Synthetic sample dataset

**This dataset is fully synthetic. It contains no real H&M data.** Every customer, article and
transaction was invented by `scripts/make_sample.py` from random draws and text templates; no real
H&M row was used, copied or derived. It only mimics the *shape* (columns, types, quirks) of the
H&M Personalized Fashion Recommendations data so CI, tests and demos run without a Kaggle account.

## Regenerate

```bash
uv run scripts/make_sample.py --seed 42
```

Deterministic for a given seed and library versions (numpy Generator). Flags: `--customers`,
`--articles`, `--lines`, `--out`.

## Files and row counts

| File | Rows | Size (KB) |
|---|---:|---:|
| `transactions.parquet` | 195,349 | 1,043 |
| `customers.parquet` | 5,000 | 202 |
| `articles.parquet` | 2,000 | 57 |

Columns and types follow the bronze contract in `scripts/hm_schema.py`. Parquet is zstd-compressed.
Date range: 2018-09-20 to 2020-09-22 (as-of date 2020-09-22). Hashes: see `sample_manifest.json`.

## Patterns baked in

- **COVID store closure**: from 2020-03-16 to 2020-06-01, store (channel 1) line volume drops by about
  two thirds while online (channel 2) rises by about a third; stores recover partially afterwards.
  Measured weekly means (lines/week), 8 weeks before vs the 11 closure weeks: store 1648.9 -> 627.5
  (x0.381), online 611.2 -> 814.8 (x1.333).
- **Segments differ**: Sport and Divided are online-heavy; Ladieswear aged 35-54 is store-heavy and so
  drives most of the store drop (useful for root-cause analysis by index group / age band).
- **Duplicate lines**: about 3% of lines are exact repeats (same customer, day, article, price, channel),
  mimicking multiple units. They are kept on purpose.
- **Null rates**: age about 1.5% null; `FN` and `Active` are 1.0 or null; `club_member_status` and
  `fashion_news_frequency` have a few nulls; `detail_desc` about 3% null.
- **Article launches**: about 30% of articles first sell in the first 8 weeks, the rest are introduced
  progressively until mid-2020 (with a launch-week boost).
- **Seasonality**: summer / winter article mix, December peak, summer sale (July to mid-August) and
  post-Christmas sale discounts, Black Friday spikes, weekend peaks.
- **Prices**: scaled index (about 0.003 to 0.6) like the real data, times a discrete discount factor.
- **Customers**: heavy-tailed visit frequency (many 1-3 visit customers), first purchases spread over
  the period, category preferences by age band and a gender-like pattern; `article_id` is a 10-digit
  zero-padded string and `customer_id` a 64-hex sha256 of an invented label.
