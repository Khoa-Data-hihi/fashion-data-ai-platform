# Data discovery (Phase 0)

Purpose: profile the three bronze H&M tables (transactions, customers, articles) and record which known
data quirks are confirmed, so every later model and metric rests on checked facts. Aggregates only; no raw
rows or ids are ever written here.

Regenerate the generated sections (they sit between `<!-- profile:... -->` markers; the rest of this file is kept):

```bash
uv run python scripts/profile_data.py --source sample                  # synthetic sample, runs anywhere
uv run python scripts/fetch_data.py && uv run python scripts/profile_data.py --source raw   # real data
```

## Data quirks checklist

| Quirk | Why it matters | How handled | Status |
|---|---|---|---|
| `price` is scaled | Not currency; reporting EUR/USD would be wrong | Always called "price index"; BR01 gross sales only | Confirmed on sample (index 0.0015 to 0.26); pending on real data |
| `sales_channel_id` mapping (BR05) | Undocumented; wrong mapping flips store vs online KPIs | Assumed 1=Store, 2=Online; verified by the spring 2020 closure check | Confirmed on sample (synthetic, by construction); pending on real data |
| `article_id` leading zero | Integer cast breaks joins to articles | Kept as text (10 chars) end to end | Confirmed on sample (all length 10); pending on real data |
| Duplicate lines are real units | Deduplicating would understate units and sales | Never deduplicate; share reported in profile | Confirmed on sample (about 6% of lines); pending on real data |
| No baskets or receipts | No order id for items per basket | Visit = customer x day x channel (BR04) | Confirmed on sample (visit counts computed on that grain); pending on real data |
| Null ages | Age bands and age-based segments need an Unknown bucket | BR07 band "Unknown" keeps nulls visible | Confirmed on sample (about 1.6% null); pending on real data |
| `club_member_status` values | Glossary assumes ACTIVE / PRE-CREATE / LEFT CLUB (unverified) | Profile prints an explicit match line | Confirmed on sample (synthetic, matches by construction); pending on real data |
| Date range | Defines warm-ups (BR03, BR08) and the frozen clock | `as_of_date` = 2020-09-22; data starts 2018-09-20 | Confirmed on sample; pending on real data |
| Future dates | Rows after the as-of date would break the frozen clock | Profile counts rows with t_dat > 2020-09-22 | Confirmed on sample (0 rows); pending on real data |

## Sample profile

<!-- profile:sample:start -->
## Profile: sample (synthetic)

Generated 2026-12-07 by `scripts/profile_data.py --source sample`. **Synthetic data: no real H&M rows.** Aggregates only. Hashes (truncated): `transactions.parquet` sha256 `78fc47d1fa24...`; `customers.parquet` sha256 `d7bf210ce77a...`; `articles.parquet` sha256 `ec7fd68012db...`.

### Row counts and date range

| table | rows |
|---|---|
| transactions | 195,349 |
| customers | 5,000 |
| articles | 2,000 |

Date range: **2018-09-20** to **2020-09-22** (734 distinct days; expected 2018-09-20 to 2020-09-22).

Future-dated rows (t_dat > 2020-09-22): **0**.

### Channel split

| sales_channel_id | lines | share |
|---|---|---|
| 1 | 134,986 | 69.10% |
| 2 | 60,363 | 30.90% |

### Weekly lines (ISO weeks)

| channel | full ISO weeks | min | median | max |
|---|---|---|---|---|
| 1 | 104 | 528 | 1,323.5 | 2,230 |
| 2 | 104 | 243 | 542.0 | 953 |
| all | 104 | 905 | 1,823.0 | 3,020 |

Summary excludes the first and last (partial) weeks of the period.

Weekly lines around the 2020 closure (week = ISO Monday):

| week start | window | channel 1 | channel 2 |
|---|---|---|---|
| 2020-01-20 | baseline | 1,734 | 597 |
| 2020-01-27 | baseline | 1,644 | 573 |
| 2020-02-03 | baseline | 1,593 | 690 |
| 2020-02-10 | baseline | 1,546 | 602 |
| 2020-02-17 | baseline | 1,672 | 589 |
| 2020-02-24 | baseline | 1,633 | 620 |
| 2020-03-02 | baseline | 1,584 | 633 |
| 2020-03-09 | baseline | 1,785 | 586 |
| 2020-03-16 | closure | 739 | 712 |
| 2020-03-23 | closure | 579 | 779 |
| 2020-03-30 | closure | 649 | 831 |
| 2020-04-06 | closure | 555 | 894 |
| 2020-04-13 | closure | 589 | 834 |
| 2020-04-20 | closure | 655 | 756 |
| 2020-04-27 | closure | 528 | 841 |
| 2020-05-04 | closure | 629 | 917 |
| 2020-05-11 | closure | 624 | 815 |
| 2020-05-18 | closure | 676 | 770 |
| 2020-05-25 | closure | 680 | 814 |
| 2020-06-01 | closure | 896 | 766 |

### BR05 channel mapping verdict

| channel | mean weekly lines, 8 weeks before 2020-03-16 | mean weekly lines, 2020-03-16..2020-06-01 | change |
|---|---|---|---|
| 1 | 1,648.9 | 649.9 | -60.6% |
| 2 | 611.2 | 810.8 | +32.6% |

- channel 1 behaves like Store (drops >= 30%)
- channel 2 behaves like Online (rises or drops < 30%)

**BR05 verdict: `1=Store, 2=Online` is SUPPORTED** (channel 1 collapses, channel 2 does not).

### Duplicate lines

Lines sharing customer + article + day + price + channel with another line: **11,904** of 195,349 (**6.09%**). These are real repeated units and are kept (never deduplicated).

### Price distribution (price index)

| min | p01 | p25 | median | p75 | p99 | max |
|---|---|---|---|---|---|---|
| 0.0015 | 0.0045 | 0.0167 | 0.0259 | 0.0416 | 0.1566 | 0.2598 |

Values are a scaled **price index**, not currency.

### Customer activity

Lines per customer (customers with at least one purchase):

| lines | min | p25 | median | p75 | p90 | p99 | max | mean |
|---|---|---|---|---|---|---|---|---|
| per customer | 1 | 3 | 9 | 49 | 118.9 | 301.2 | 749 | 39.6889 |

Visits per customer:

| visits (customer x day x channel) | min | p25 | median | p75 | p90 | p99 | max | mean |
|---|---|---|---|---|---|---|---|---|
| per customer | 1 | 2 | 4 | 23 | 54 | 132.0 | 304 | 18.1237 |

Customers with 0 purchases: **78** of 5,000 (**1.56%**).

### Age (BR07)

Age null share: **1.58%** (age range 16 to 80).

| age band (BR07) | customers | share |
|---|---|---|
| <25 | 932 | 18.64% |
| 25-34 | 1,259 | 25.18% |
| 35-44 | 946 | 18.92% |
| 45-54 | 798 | 15.96% |
| 55+ | 986 | 19.72% |
| Unknown | 79 | 1.58% |

### Club status, news frequency, FN/Active

`club_member_status`:

| value | customers | share |
|---|---|---|
| ACTIVE | 4,561 | 91.22% |
| PRE-CREATE | 390 | 7.80% |
| NULL | 34 | 0.68% |
| LEFT CLUB | 15 | 0.30% |

Glossary assumes ['ACTIVE', 'LEFT CLUB', 'PRE-CREATE']; observed non-null values ['ACTIVE', 'LEFT CLUB', 'PRE-CREATE']. **matches assumption: yes**

`fashion_news_frequency`:

| value | customers | share |
|---|---|---|
| NONE | 3,049 | 60.98% |
| Regularly | 1,802 | 36.04% |
| NULL | 87 | 1.74% |
| Monthly | 62 | 1.24% |

Null share of `FN`: **63.08%**; of `Active`: **34.92%**.

### Articles

| column | distinct values |
|---|---|
| index_group_name | 5 |
| product_group_name | 9 |
| garment_group_name | 22 |
| department_name | 42 |
| colour_group_name | 18 |

`detail_desc` null share: **3.25%**.

Articles by first-sale week since the data start:

| first sale | articles | share |
|---|---|---|
| first 8 weeks (excluded, BR08) | 549 | 27.45% |
| weeks 9-26 | 326 | 16.30% |
| weeks 27-52 | 451 | 22.55% |
| week 53 or later | 661 | 33.05% |
| never sold | 13 | 0.65% |

### New customers (BR03 warm-up)

| first purchase | customers |
|---|---|
| before 2019-03-01 (warm-up, BR03) | 2,879 |
| 2019-03-01 or later | 2,043 |

First-purchase month counts:

| month | customers |
|---|---|
| 2018-09 | 482 |
| 2018-10 | 1,343 |
| 2018-11 | 708 |
| 2018-12 | 121 |
| 2019-01 | 108 |
| 2019-02 | 117 |
| 2019-03 | 113 |
| 2019-04 | 114 |
| 2019-05 | 101 |
| 2019-06 | 106 |
| 2019-07 | 130 |
| 2019-08 | 119 |
| 2019-09 | 112 |
| 2019-10 | 108 |
| 2019-11 | 118 |
| 2019-12 | 143 |
| 2020-01 | 110 |
| 2020-02 | 99 |
| 2020-03 | 87 |
| 2020-04 | 70 |
| 2020-05 | 81 |
| 2020-06 | 98 |
| 2020-07 | 134 |
| 2020-08 | 125 |
| 2020-09 | 75 |

### Keys and ids

Orphan keys: transactions with unknown customer **0**; with unknown article **0**.

`article_id` text length (leading zeros kept; expected 10 everywhere):

| table | length | rows |
|---|---|---|
| transactions | 10 | 195,349 |
| articles | 10 | 2,000 |

Articles whose id starts with `0`: **2,000**.
<!-- profile:sample:end -->

### Interpretation (sample)

The sample is **synthetic**: `scripts/make_sample.py` invented every row to mimic the shape and quirks of
the H&M data. These results therefore validate the **profiling tooling and the checks**, not facts about
H&M. In particular, the BR05 verdict (channel 1 drops by about 60% during the 2020 closure while channel 2
rises by about a third) is built into the generator, and the club status values match the glossary because
the generator uses them. The same checks must be re-run on the real data before BR05 can be marked
`confirmed: true` and the glossary values treated as facts.

## Real data profile

<!-- profile:raw:start -->
pending: run `uv run python scripts/fetch_data.py` then `uv run python scripts/profile_data.py --source raw`
<!-- profile:raw:end -->
