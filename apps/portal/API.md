# Portal API

JSON API of the portal backend (`apps/portal/`, FastAPI). Read by the front-end agents: every endpoint below is
implemented, tested, and listed in the OpenAPI schema (`/api/openapi.json`, interactive docs at `/api/docs`).
A test (`tests/unit/test_portal_api_doc.py`) keeps this file and the application routes in agreement: every
`### METHOD /path` heading must be a real route and every route must have a heading.

Run: `uv run uvicorn apps.portal.main:app` serves the API under `/api/...` and the static front end
(`apps/portal/static/`) at `/`. No login, CORS off (same origin), read-only warehouse.

## Conventions

**Envelope.** Every success is `{"data": ..., "meta": {...}}`:

```json
{"data": {"...": "..."},
 "meta": {"data_through": "2020-09-22", "as_of_date": "2020-09-22", "target": "sample", "synthetic": true,
          "caveats": ["..."]}}
```

- `meta.data_through` is the last day in the data; `meta.as_of_date` is the frozen clock ("today"). Show
  "Data as of {as_of_date}" on every page. `meta.synthetic` is true for the sample target (synthetic data, not H&M rows).
- `meta.caveats` are short plain sentences for people (at most 4, unique, most important first, each at most 220
  characters, sentence case): the tool notes rewritten by `apps/portal/caveats.py`. Known topics become one fixed
  sentence each (synthetic sample, assumed channel mapping BR05, price index BR01, rows that must not be added up,
  partial periods, offline evaluation, BR03, BR04, BR07, BR08, BR09, BR11, BR12); developer hints (function calls,
  parameter names, backticks, file paths) and AI wording are dropped. The MCP tools keep the full notes for agents.
  Data note fields (`note`, `notes`, `caveat`, `caveats` anywhere in `data`, except chart `annotations`) get the same
  treatment. Show the caveats next to the numbers, as written; never parse them for rule ids.
- Money-like numbers are a **price index**, never a currency.
- Do no business maths in the browser: percent metrics arrive as fractions plus `display` strings; ratios and totals
  come from the API; `(All)` rows are never the sum of other rows.

**Errors.** `{"error": {"code", "message", "hint"}}` with the status codes below. `hint` says how to fix it.

| Status | Meaning | Examples of `code` |
|---|---|---|
| 400 | invalid input or a tool refusal | `invalid_input`, `refused`, `unknown_period`, `ambiguous_customer`, `review_refused` |
| 403 | switched off | `review_disabled`, `scope_denied` |
| 404 | unknown thing, or Ask AI not configured | `not_found`, `unknown_customer`, `unknown_report`, `unknown_tree`, `unknown_metric`, `ask_not_configured` |
| 405 | wrong method | `method_not_allowed` |
| 429 | Ask AI daily limit | `ask_limit_reached` |
| 500 | unexpected (details only in the server log) | `internal_error`, `database_error` |
| 503 | warehouse or search index missing | `warehouse_missing`, `index_missing`, `unavailable`, `no_data`, `manifest_missing` |

**Customer ids** are never returned in full: only the first 8 characters (`d7e4f9f9`). Endpoints take that 8-character
prefix (lower-case hex) and the server resolves it; an unknown prefix is 404, an ambiguous one 400. Every response is
scrubbed, so even a leaking tool cannot put a 64-hex id on the wire (a test greps every response). Article ids are
10-character **text** (leading zero kept); articles are catalogue entities, not customers.

**Input.** Query parameters are validated (identifiers are letters, digits and underscore; labels a short safe
character set; dates ISO). Nothing from a request is ever put into SQL text: the only SQL in the portal is fixed, with
values bound as parameters. Out-of-range numbers are 400.

**Certified only.** Metrics served through the tools are certified; draft metrics are refused (400) or only listed by
`/api/catalog` with their `status` (show a "Draft metric" badge there).

**Environment** (`FDP_PORTAL_*`; the rest comes from `fdp_mcp.env`: `FDP_TARGET`, `FDP_DUCKDB_PATH`, `FDP_REPORTS_DIR`, ...):

| Variable | Default | Meaning |
|---|---|---|
| `FDP_PORTAL_ALLOW_REVIEW` | off | `1` lets `POST /api/reports/{name}/review` move a report to its next status |
| `FDP_PORTAL_STATIC_DIR` | `apps/portal/static` | Folder served at `/` |
| `FDP_PORTAL_EVENTS_FILE` | `apps/portal/events.yml` | User-provided trend annotations (empty by default) |
| `FDP_PORTAL_LOG_LEVEL` | `INFO` | Level of the request log (method, route template, status, ms; never query strings or ids) |

## Endpoints

### GET /api/status

What the portal serves and which optional parts are on. Works without a warehouse (then `warehouse.available` is false and the data fields are null). The front end reads `ask_ai.configured` to show or hide the Ask AI tab and `review_actions_enabled` to show or hide review buttons.

Example response for `GET /api/status` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "as_of_date": "2020-09-22",
    "data_through": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "warehouse": {
      "available": true,
      "file": "fdp_sample.duckdb"
    },
    "tools": {
      "count": 20
    },
    "metrics": {
      "certified": 41,
      "draft": 0,
      "deprecated": 0,
      "by_domain": {
        "customer": {
          "certified": 14,
          "draft": 0,
          "deprecated": 0
        },
        "product": {
          "certified": 8,
          "draft": 0,
          "deprecated": 0
        },
        "reco": {
          "certified": 6,
          "draft": 0,
          "deprecated": 0
        },
        "sales": {
          "certified": 13,
          "draft": 0,
          "deprecated": 0
        }
      }
    },
    "ask_ai": {
      "configured": false,
      "model": "claude-sonnet-5-5",
      "daily_limit": 50,
      "used_today": 0
    },
    "review_actions_enabled": false,
    "version": {
      "app": "0.1.0",
      "api": "1",
      "python": "3.12.10"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": []
  }
}
```

### GET /api/overview

KPI tiles for the last COMPLETE ISO week versus the week before, the weekly sales series for the last 26 complete weeks, the number of open alerts (rules A5, A9, A10) and the freshness statement. `annotations` lists events from `apps/portal/events.yml` that overlap the series (empty by default), shaped like the trends annotations plus `period`, the first week of the series each one touches. `note` on the `online_share` tile carries the plain BR05 caveat sentence (null on the other tiles). Percent metrics are fractions (0.3076) and also come with `display` strings; `change_points` is the change in percentage points. Do the arithmetic nowhere else: use `display`, `change_display`.

Example response for `GET /api/overview` (lists cut to 3 items, aggregates only):

```json
{
  "data": {
    "kpis": [
      {
        "id": "sales",
        "label": "Sales (price index)",
        "unit": "price index",
        "status": "certified",
        "period": "2020-W38",
        "previous_period": "2020-W37",
        "value": 72.9709,
        "previous": 78.1012,
        "abs_change": -5.1303,
        "pct_change": -6.57,
        "direction": "down",
        "display": "73.0",
        "previous_display": "78.1",
        "note": null,
        "change_display": "-6.6%"
      },
      {
        "id": "units",
        "label": "Units",
        "unit": "units",
        "status": "certified",
        "period": "2020-W38",
        "previous_period": "2020-W37",
        "value": 2298,
        "previous": 2464,
        "abs_change": -166,
        "pct_change": -6.74,
        "direction": "down",
        "display": "2,298",
        "previous_display": "2,464",
        "note": null,
        "change_display": "-6.7%"
      },
      {
        "id": "visits",
        "label": "Visits",
        "unit": "visits",
        "status": "certified",
        "period": "2020-W38",
        "previous_period": "2020-W37",
        "value": 1081,
        "previous": 1095,
        "abs_change": -14,
        "pct_change": -1.28,
        "direction": "down",
        "display": "1,081",
        "previous_display": "1,095",
        "note": null,
        "change_display": "-1.3%"
      },
      "... (2 more)"
    ],
    "sales_series": {
      "metric": "sales",
      "unit": "price index",
      "grain": "week",
      "points": [
        {
          "period": "2020-W13",
          "period_start": "2020-03-23",
          "period_end": "2020-03-29",
          "value": 46.2111
        },
        {
          "period": "2020-W14",
          "period_start": "2020-03-30",
          "period_end": "2020-04-05",
          "value": 50.662
        },
        {
          "period": "2020-W15",
          "period_start": "2020-04-06",
          "period_end": "2020-04-12",
          "value": 46.535
        },
        "... (23 more)"
      ]
    },
    "open_alerts": {
      "count": 1,
      "rules": [
        "A5",
        "A9",
        "A10"
      ],
      "by_rule": {
        "A5": 0,
        "A9": 1,
        "A10": 0
      },
      "top": [
        {
          "id": "A9:sales.online_share.2020-W35",
          "rule": "A9",
          "severity": "warning",
          "title": "online_share moved +6.1 percentage points week over week (2020-W34 to 2020-W35)"
        }
      ]
    },
    "annotations": [],
    "freshness": {
      "statement": "Data as of 2020-09-22 (frozen clock: 'today' is always 2020-09-22). KPIs compare the last complete ISO week 2020-W38 (2020-09-14 to 2020-...",
      "data_through": "2020-09-22",
      "as_of_date": "2020-09-22",
      "last_complete_week": "2020-W38",
      "previous_week": "2020-W37",
      "partial_week": "2020-W39"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Store and online are read from a channel code that is assumed and not confirmed yet.",
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available."
    ]
  }
}
```

### GET /api/metrics

Catalog of certified metrics per domain with the grains and dimensions that `/api/trends` accepts for each (for the Trends selectors). `trend.available` is false for the reco domain (no daily grain). Draft metrics are not listed (`not_listed_draft` counts them).

Example response for `GET /api/metrics` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "domains": [
      {
        "domain": "customer",
        "has_daily_grain": true,
        "period_types": [
          "ltd",
          "week",
          "... (1 more)"
        ],
        "metrics": [
          {
            "id": "active_customers",
            "label": "Active customers",
            "unit": "customers",
            "additivity": "non_additive",
            "status": "certified",
            "percent": false,
            "description": "Distinct customers with at least one purchase in the period (BR02, period flavour). Same definition as the sales domain. Adds up across t...",
            "trend": {
              "available": true,
              "grains": [
                "week",
                "month"
              ],
              "dimensions": [
                {
                  "id": "age_band",
                  "label": "Age band",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                {
                  "id": "club_member_status",
                  "label": "Club member status",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                "... (2 more)"
              ]
            }
          },
          {
            "id": "new_customers",
            "label": "New customers",
            "unit": "customers",
            "additivity": "additive",
            "status": "certified",
            "percent": false,
            "description": "Customers whose first purchase seen in the data falls in the period and is reportable (on or after 2019-03-01, BR03). A customer is new o...",
            "trend": {
              "available": true,
              "grains": [
                "day",
                "week",
                "... (1 more)"
              ],
              "dimensions": [
                {
                  "id": "age_band",
                  "label": "Age band",
                  "grains": [
                    "day",
                    "week",
                    "... (1 more)"
                  ]
                },
                {
                  "id": "club_member_status",
                  "label": "Club member status",
                  "grains": [
                    "day",
                    "week",
                    "... (1 more)"
                  ]
                },
                "... (2 more)"
              ]
            }
          },
          "... (12 more)"
        ],
        "dimensions": [
          {
            "id": "age_band",
            "label": "Age band",
            "values": [
              "<25",
              "25-34",
              "... (4 more)"
            ]
          },
          {
            "id": "club_member_status",
            "label": "Club member status",
            "values": [
              "ACTIVE",
              "PRE-CREATE",
              "... (2 more)"
            ]
          },
          "... (2 more)"
        ]
      },
      {
        "domain": "product",
        "has_daily_grain": true,
        "period_types": [
          "ltd",
          "week",
          "... (1 more)"
        ],
        "metrics": [
          {
            "id": "articles_sold",
            "label": "Articles sold",
            "unit": "articles",
            "additivity": "non_additive",
            "status": "certified",
            "percent": false,
            "description": "Distinct articles with at least one sale in the period. Adds up across the values of ONE product dimension (one value per article) but ne...",
            "trend": {
              "available": true,
              "grains": [
                "week",
                "month"
              ],
              "dimensions": [
                {
                  "id": "index_group",
                  "label": "Index group",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                {
                  "id": "product_type",
                  "label": "Product type",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                "... (3 more)"
              ]
            }
          },
          {
            "id": "new_articles",
            "label": "New articles",
            "unit": "articles",
            "additivity": "additive",
            "status": "certified",
            "percent": false,
            "description": "Articles whose first sale seen in the data falls in the period, excluding articles first sold in the first 8 weeks of the data (launch-ce...",
            "trend": {
              "available": true,
              "grains": [
                "week",
                "month"
              ],
              "dimensions": [
                {
                  "id": "index_group",
                  "label": "Index group",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                {
                  "id": "product_type",
                  "label": "Product type",
                  "grains": [
                    "week",
                    "month"
                  ]
                },
                "... (3 more)"
              ]
            }
          },
          "... (6 more)"
        ],
        "dimensions": [
          {
            "id": "index_group",
            "label": "Index group",
            "values": [
              "Ladieswear",
              "Divided",
              "... (3 more)"
            ]
          },
          {
            "id": "product_type",
            "label": "Product type",
            "values": []
          },
          "... (3 more)"
        ]
      },
      "... (2 more)"
    ],
    "not_listed_draft": 0
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Only certified metrics are listed; draft metrics are not shown."
    ]
  }
}
```

### GET /api/trends

A metric over time through the `get_trend` tool. Refusals (unknown or draft metric, unsupported grain/dimension, range too long) come back as 400 with the tool's message. `annotations` holds events from `apps/portal/events.yml` that overlap the range; each is labelled `annotation, not from the data` (empty by default).

| Parameter | Required | Meaning |
|---|---|---|
| `metric` | yes | Metric id from `/api/metrics` |
| `grain` | no (week) | `day`, `week` or `month` |
| `start` | yes | ISO date YYYY-MM-DD |
| `end` | yes | ISO date |
| `domain` | no (sales) | `sales`, `customer` or `product` |
| `dim` | no | One dimension id (the series then has one line per value; `group` is `(All)` without it) |

Example response for `GET /api/trends?metric=sales&grain=week&start=2020-03-02&end=2020-09-22` (lists cut to 3 items, aggregates only):

```json
{
  "data": {
    "domain": "sales",
    "metric": "sales",
    "grain": "week",
    "range": {
      "start": "2020-03-02",
      "end": "2020-09-22"
    },
    "dimension": null,
    "source": "daily mart (additive: summed per bucket; ratios recomputed from summed parts)",
    "series": [
      {
        "period": "2020-W10",
        "period_start": "2020-03-02",
        "group": "(All)",
        "value": 80.7016507,
        "partial_bucket": false
      },
      {
        "period": "2020-W11",
        "period_start": "2020-03-09",
        "group": "(All)",
        "value": 83.74693895,
        "partial_bucket": false
      },
      {
        "period": "2020-W12",
        "period_start": "2020-03-16",
        "group": "(All)",
        "value": 51.92501323,
        "partial_bucket": false
      },
      "... (27 more)"
    ],
    "summary": {
      "(All)": {
        "n": 30,
        "min": {
          "period": "2020-W39",
          "value": 19.214507
        },
        "max": {
          "period": "2020-W11",
          "value": 83.746939
        },
        "last": {
          "period": "2020-W39",
          "value": 19.214507
        },
        "largest_change": {
          "from": "2020-W38",
          "to": "2020-W39",
          "p1": 72.970901,
          "p2": 19.214507,
          "change": -53.756393,
          "pct_change": -73.67
        }
      }
    },
    "metric_info": {
      "id": "sales",
      "label": "Sales (price index)",
      "unit": "price index",
      "additivity": "additive",
      "status": "certified"
    },
    "annotations": []
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Periods that are not finished yet are marked partial; do not compare them with complete periods.",
      "Weeks run from Monday to Sunday.",
      "Series are aggregates; the largest change is the biggest absolute move between two consecutive periods."
    ]
  }
}
```

### GET /api/customers/segments

Active customers, repeat rate, new share and omnichannel share by age band, club member status, fashion-news frequency and preferred channel, for life-to-date (`ltd`) and the last complete month. `total` holds the `(All)` rows: segment rows never add up to them. Sales per segment is not offered (the customer domain has no certified sales metric).

Example response for `GET /api/customers/segments` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "periods": {
      "ltd": "LTD",
      "month": "2020-08"
    },
    "metrics": [
      {
        "id": "active_customers",
        "label": "Active customers",
        "unit": "customers",
        "additivity": "non_additive",
        "status": "certified"
      },
      {
        "id": "repeat_rate",
        "label": "Repeat rate",
        "unit": "%",
        "additivity": "ratio",
        "status": "certified",
        "formula": "repeat_customers / active_customers",
        "percent": true
      },
      "... (2 more)"
    ],
    "total": {
      "ltd": {
        "value": "(All)",
        "active_customers": 4922,
        "repeat_rate": 0.75518082,
        "new_share": 0.41507517,
        "omnichannel_share": 0.60138155,
        "display": {
          "repeat_rate": "75.5%",
          "new_share": "41.5%",
          "omnichannel_share": "60.1%"
        }
      },
      "month": {
        "value": "(All)",
        "active_customers": 1949,
        "repeat_rate": 0.56644433,
        "new_share": 0.06413545,
        "omnichannel_share": 0.35402771,
        "display": {
          "repeat_rate": "56.6%",
          "new_share": "6.4%",
          "omnichannel_share": "35.4%"
        }
      }
    },
    "dimensions": [
      {
        "id": "age_band",
        "ltd": [
          {
            "value": "25-34",
            "active_customers": 1241,
            "repeat_rate": 0.76309428,
            "new_share": 0.4077357,
            "omnichannel_share": 0.64302981,
            "display": {
              "repeat_rate": "76.3%",
              "new_share": "40.8%",
              "omnichannel_share": "64.3%"
            }
          },
          {
            "value": "55+",
            "active_customers": 968,
            "repeat_rate": 0.74483471,
            "new_share": 0.41012397,
            "omnichannel_share": 0.56095041,
            "display": {
              "repeat_rate": "74.5%",
              "new_share": "41.0%",
              "omnichannel_share": "56.1%"
            }
          },
          "... (4 more)"
        ],
        "month": [
          {
            "value": "25-34",
            "active_customers": 499,
            "repeat_rate": 0.60921844,
            "new_share": 0.05410822,
            "omnichannel_share": 0.41683367,
            "display": {
              "repeat_rate": "60.9%",
              "new_share": "5.4%",
              "omnichannel_share": "41.7%"
            }
          },
          {
            "value": "35-44",
            "active_customers": 389,
            "repeat_rate": 0.52442159,
            "new_share": 0.07455013,
            "omnichannel_share": 0.30077121,
            "display": {
              "repeat_rate": "52.4%",
              "new_share": "7.5%",
              "omnichannel_share": "30.1%"
            }
          },
          "... (4 more)"
        ]
      },
      {
        "id": "club_member_status",
        "ltd": [
          {
            "value": "ACTIVE",
            "active_customers": 4486,
            "repeat_rate": 0.75390103,
            "new_share": 0.41484619,
            "omnichannel_share": 0.59942042,
            "display": {
              "repeat_rate": "75.4%",
              "new_share": "41.5%",
              "omnichannel_share": "59.9%"
            }
          },
          {
            "value": "PRE-CREATE",
            "active_customers": 387,
            "repeat_rate": 0.77777778,
            "new_share": 0.39276486,
            "omnichannel_share": 0.63565891,
            "display": {
              "repeat_rate": "77.8%",
              "new_share": "39.3%",
              "omnichannel_share": "63.6%"
            }
          },
          "... (2 more)"
        ],
        "month": [
          {
            "value": "ACTIVE",
            "active_customers": 1772,
            "repeat_rate": 0.56489842,
            "new_share": 0.06489842,
            "omnichannel_share": 0.3510158,
            "display": {
              "repeat_rate": "56.5%",
              "new_share": "6.5%",
              "omnichannel_share": "35.1%"
            }
          },
          {
            "value": "PRE-CREATE",
            "active_customers": 160,
            "repeat_rate": 0.5875,
            "new_share": 0.05625,
            "omnichannel_share": 0.40625,
            "display": {
              "repeat_rate": "58.8%",
              "new_share": "5.6%",
              "omnichannel_share": "40.6%"
            }
          },
          "... (2 more)"
        ]
      },
      "... (2 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Store and online are read from a channel code that is assumed and not confirmed yet.",
      "Segment rows overlap or are separate views, so do not add them up; use the total row instead.",
      "Sales per customer segment are not shown on this page: the customer figures include no certified sales figure."
    ]
  }
}
```

### GET /api/customers/cohort

Retention matrix from `gold.mart_customer_cohort` (fixed SQL): one row per first-purchase month, one cell per months since first purchase; `retention` = active_customers / cohort_size. `is_partial` marks unfinished months and the cohort month still running.

Example response for `GET /api/customers/cohort` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "retention_definition": "retention = active_customers in month k / cohort_size (customers whose first purchase was in the cohort month)",
    "months": [
      0,
      1,
      "... (17 more)"
    ],
    "cohorts": [
      {
        "cohort_month": "2019-03",
        "cohort_size": 113,
        "is_partial": false,
        "cells": [
          {
            "months_since_first": 0,
            "active_customers": 113,
            "retention": 1.0,
            "is_partial": false
          },
          {
            "months_since_first": 1,
            "active_customers": 43,
            "retention": 0.380531,
            "is_partial": false
          },
          "... (17 more)"
        ]
      },
      {
        "cohort_month": "2019-04",
        "cohort_size": 114,
        "is_partial": false,
        "cells": [
          {
            "months_since_first": 0,
            "active_customers": 114,
            "retention": 1.0,
            "is_partial": false
          },
          {
            "months_since_first": 1,
            "active_customers": 50,
            "retention": 0.438596,
            "is_partial": false
          },
          "... (16 more)"
        ]
      },
      "... (17 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Months that are not finished at the as-of date are marked partial: a low value there is not a drop in retention.",
      "Cohorts are small in the sample (a few dozen to ~130 customers): treat single cells as noisy."
    ]
  }
}
```

### GET /api/products/concentration

Monthly `top1pct_concentration` (share of sales from the top 1% of articles) and `articles_sold`. The last month is partial (`is_partial`).

Example response for `GET /api/products/concentration` (lists cut to 3 items, aggregates only):

```json
{
  "data": {
    "metrics": [
      {
        "id": "top1pct_concentration",
        "label": "Top 1% sales concentration",
        "unit": "%",
        "additivity": "ratio",
        "status": "certified",
        "formula": "top1pct_sales / sales",
        "percent": true
      },
      {
        "id": "articles_sold",
        "label": "Articles sold",
        "unit": "articles",
        "additivity": "non_additive",
        "status": "certified"
      }
    ],
    "series": [
      {
        "period": "2018-09",
        "period_start": "2018-09-01",
        "period_end": "2018-09-30",
        "is_partial": true,
        "top1pct_concentration": 0.07522296,
        "articles_sold": 262,
        "display": "7.5%"
      },
      {
        "period": "2018-10",
        "period_start": "2018-10-01",
        "period_end": "2018-10-31",
        "is_partial": false,
        "top1pct_concentration": 0.12431418,
        "articles_sold": 458,
        "display": "12.4%"
      },
      {
        "period": "2018-11",
        "period_start": "2018-11-01",
        "period_end": "2018-11-30",
        "is_partial": false,
        "top1pct_concentration": 0.1707182,
        "articles_sold": 576,
        "display": "17.1%"
      },
      "... (22 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Periods that are not finished yet are marked partial; do not compare them with complete periods."
    ]
  }
}
```

### GET /api/products/lifecycle

Sales per active article by weeks since launch and index group, from `gold.mart_product_lifecycle` (fixed SQL; complete weeks only; launch-censored articles excluded by the mart).

| Parameter | Required | Meaning |
|---|---|---|
| `max_weeks` | no (26) | 1 to 52 |

Example response for `GET /api/products/lifecycle` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "definition": "sales per active article = sum(sales) / sum(articles_active) over all launch weeks, by weeks since the launch week (0 = launch week)",
    "unit": "price index per active article",
    "max_weeks": 26,
    "index_groups": [
      {
        "index_group": "Baby/Children",
        "points": [
          {
            "weeks_since_launch": 0,
            "sales_per_active_article": 0.050274,
            "articles_active": 194,
            "launch_cohorts": 78
          },
          {
            "weeks_since_launch": 1,
            "sales_per_active_article": 0.083732,
            "articles_active": 127,
            "launch_cohorts": 78
          },
          "... (25 more)"
        ]
      },
      {
        "index_group": "Divided",
        "points": [
          {
            "weeks_since_launch": 0,
            "sales_per_active_article": 0.085569,
            "articles_active": 254,
            "launch_cohorts": 83
          },
          {
            "weeks_since_launch": 1,
            "sales_per_active_article": 0.149652,
            "articles_active": 161,
            "launch_cohorts": 83
          },
          "... (25 more)"
        ]
      },
      "... (3 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Articles already selling when the data starts are left out, because their launch date is unknown.",
      "Late weeks pool fewer launch cohorts: read the right end of a curve with care."
    ]
  }
}
```

### GET /api/products/top

Top articles by sales for a period (fixed SQL on `gold.fact_sales_line` and `gold.dim_article`). `article_id` is text. Articles are catalogue entities, not customers. Sales are a price index. `periods` lists the valid periods of the chosen `period_type`, oldest first (for the selector).

| Parameter | Required | Meaning |
|---|---|---|
| `period_type` | no (month; week if `period` is a week label) | `week`, `month` or `ltd` |
| `period` | no (latest complete) | Period label such as `2020-W38` or `2020-08` |
| `limit` | no (10) | 1 to 25 |

Example response for `GET /api/products/top?period_type=week&limit=3` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "period_type": "week",
    "period": "2020-W38",
    "period_start": "2020-09-14",
    "period_end": "2020-09-20",
    "is_partial": false,
    "unit": "price index",
    "limit": 3,
    "articles": [
      {
        "rank": 1,
        "article_id": "0994655001",
        "product_name": "Luna skirt",
        "index_group": "Ladieswear",
        "product_type": "Skirt",
        "colour_group": "White",
        "sales": 2.138319,
        "units": 37,
        "sales_share": 0.029304
      },
      {
        "rank": 2,
        "article_id": "0945533001",
        "product_name": "Iris skirt",
        "index_group": "Ladieswear",
        "product_type": "Skirt",
        "colour_group": "Beige",
        "sales": 0.745496,
        "units": 15,
        "sales_share": 0.010216
      },
      "... (1 more)"
    ],
    "periods": [
      {"period": "2020-W38", "period_start": "2020-09-14", "period_end": "2020-09-20", "is_partial": false},
      "... (more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Sales share is an article's share of all sales in the period.",
      "This ranking uses the certified sales and units figures; it is not a metric of its own."
    ]
  }
}
```

### GET /api/products/filters

Valid values for the search filters, so the selects can be filled before the first search. Read from the local search index (no model is loaded). 503 with a how-to-fix hint when the index is not built.

Example response for `GET /api/products/filters` (lists cut to 2 items):

```json
{
  "data": {
    "filter_options": {
      "index_group": ["Baby/Children", "Divided", "... (more)"],
      "product_group": ["Accessories", "... (more)"],
      "product_type": ["Bag", "... (more)"],
      "colour_group": ["Beige", "... (more)"]
    }
  },
  "meta": {"data_through": "2020-09-22", "as_of_date": "2020-09-22", "target": "sample", "synthetic": true, "caveats": []}
}
```

### GET /api/products/search

Find articles from a free-text description through `search_articles` (local search index). 503 with a how-to-fix hint when the index is not built. `filter_options` lists the valid filter values. Each result has `description`: at most 200 characters of the catalogue `detail_desc`, or null.

| Parameter | Required | Meaning |
|---|---|---|
| `q` | yes | Free text, at most 500 characters |
| `index_group` | no | Exact value from `filter_options` |
| `product_group` | no | Exact value |
| `product_type` | no | Exact value |
| `colour_group` | no | Exact value |
| `k` | no (10) | 1 to 50 |

Example response for `GET /api/products/search?q=black%20dress&k=2` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "query": "black dress",
    "filters": {},
    "matching_articles": 2000,
    "results": [
      {
        "article_id": "0171186002",
        "product_name": "Zane dress",
        "product_type": "Dress",
        "product_group": "Garment Full body",
        "index_group": "Ladieswear",
        "garment_group": "Dresses Ladies",
        "department": "Ladies Dresses",
        "colour_group": "Black",
        "perceived_colour": "Dark Black",
        "score": 0.04728,
        "description": "Short catalogue description of the article."
      },
      {
        "article_id": "0927645001",
        "product_name": "Zane dress",
        "product_type": "Dress",
        "product_group": "Garment Full body",
        "index_group": "Divided",
        "garment_group": "Dresses Ladies",
        "department": "Divided Dresses",
        "colour_group": "Black",
        "perceived_colour": "Dark Black",
        "score": 0.043271,
        "description": "Short catalogue description of the article."
      }
    ],
    "filter_options": {
      "index_group": [
        "Baby/Children",
        "Divided",
        "... (3 more)"
      ],
      "product_group": [
        "Accessories",
        "Garment Full body",
        "... (7 more)"
      ],
      "product_type": [
        "Baby hat",
        "Baby trousers",
        "... (36 more)"
      ],
      "colour_group": [
        "Beige",
        "Black",
        "... (16 more)"
      ]
    },
    "index_status": {
      "index": "products",
      "status": "ok",
      "backend": "fastembed",
      "model": "BAAI/bge-small-en-v1.5",
      "built_at": "2026-12-07T03:47:14Z",
      "count": 2000,
      "corpus_hash": "2000:14802097350407111497"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Search reads article names, attributes and descriptions only, not images."
    ]
  }
}
```

### GET /api/products/similar/{article_id}

Articles most similar to one article through `similar_articles`. `article_id` is the 10-character text id (digits; shorter ids are zero-padded by the tool). 404 for an id that is not in the catalogue. Each result has `description` as in search.

| Parameter | Required | Meaning |
|---|---|---|
| `k` | no (10) | 1 to 50 |

Example response for `GET /api/products/similar/0171186002?k=2` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "article_id": "0171186002",
    "article": {
      "article_id": "0171186002",
      "product_name": "Zane dress",
      "product_type": "Dress",
      "product_group": "Garment Full body",
      "index_group": "Ladieswear",
      "garment_group": "Dresses Ladies",
      "department": "Ladies Dresses",
      "colour_group": "Black",
      "perceived_colour": "Dark Black"
    },
    "results": [
      {
        "article_id": "0171186001",
        "product_name": "Zane dress",
        "product_type": "Dress",
        "product_group": "Garment Full body",
        "index_group": "Ladieswear",
        "garment_group": "Dresses Ladies",
        "department": "Ladies Dresses",
        "colour_group": "Red",
        "perceived_colour": "Bright Red",
        "score": 0.973732,
        "description": "Short catalogue description of the article."
      },
      {
        "article_id": "0171186003",
        "product_name": "Zane dress",
        "product_type": "Dress",
        "product_group": "Garment Full body",
        "index_group": "Ladieswear",
        "garment_group": "Dresses Ladies",
        "department": "Ladies Dresses",
        "colour_group": "White",
        "perceived_colour": "Light White",
        "score": 0.969386,
        "description": "Short catalogue description of the article."
      }
    ],
    "index_status": {
      "index": "products",
      "status": "ok",
      "backend": "fastembed",
      "model": "BAAI/bge-small-en-v1.5",
      "built_at": "2026-12-07T03:47:14Z",
      "count": 2000,
      "corpus_hash": "2000:14802097350407111497"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Search reads article names, attributes and descriptions only, not images.",
      "Nearest articles by text embedding of name, attributes and description; the article itself is excluded."
    ]
  }
}
```

### GET /api/reco/overview

Model x breakdown quality table from the reco domain's latest evaluation run: `models` (overall, one row per model) and `breakdowns` (per age band, activity level, customer type; each row is one model in one segment). Metrics: `map_at_12`, `recall_at_12`, `coverage`, `repurchase_share`, `lift_vs_popularity_map`, `customers_evaluated`. Includes the evaluation window, the A10 status and the honest `caveat` text that the page must show.

Example response for `GET /api/reco/overview` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "metrics": [
      {
        "id": "map_at_12",
        "label": "MAP@12",
        "unit": "score 0-1",
        "additivity": "non_additive",
        "status": "certified"
      },
      {
        "id": "recall_at_12",
        "label": "Recall@12",
        "unit": "score 0-1",
        "additivity": "non_additive",
        "status": "certified"
      },
      "... (4 more)"
    ],
    "evaluation": {
      "label": "2020-09-16..2020-09-22 (cutoff 2020-09-15)",
      "window_start": "2020-09-16",
      "window_end": "2020-09-22",
      "cutoff_date": "2020-09-15",
      "runs_available": 1
    },
    "models": [
      {
        "model": "popularity",
        "description": "Most-sold articles of the last weeks, the same list for everyone (the baseline every lift is measured against).",
        "metrics": {
          "map_at_12": 0.0231,
          "recall_at_12": 0.0702,
          "coverage": 0.006,
          "repurchase_share": 0.2419,
          "lift_vs_popularity_map": 1.0,
          "customers_evaluated": 840
        }
      },
      {
        "model": "age_band_popularity",
        "description": "Most-sold articles inside the customer's age band.",
        "metrics": {
          "map_at_12": 0.0284,
          "recall_at_12": 0.0724,
          "coverage": 0.0205,
          "repurchase_share": 0.2453,
          "lift_vs_popularity_map": 1.2297,
          "customers_evaluated": 840
        }
      },
      "... (3 more)"
    ],
    "breakdowns": [
      {
        "id": "age_band",
        "rows": [
          {
            "model": "popularity",
            "segment": "25-34",
            "metrics": {
              "map_at_12": 0.0206,
              "recall_at_12": 0.0491,
              "coverage": 0.006,
              "repurchase_share": 0.2512,
              "lift_vs_popularity_map": 1.0,
              "customers_evaluated": 200
            }
          },
          {
            "model": "age_band_popularity",
            "segment": "25-34",
            "metrics": {
              "map_at_12": 0.0106,
              "recall_at_12": 0.0487,
              "coverage": 0.006,
              "repurchase_share": 0.2483,
              "lift_vs_popularity_map": 0.5128,
              "customers_evaluated": 200
            }
          },
          "... (28 more)"
        ]
      },
      {
        "id": "activity_level",
        "rows": [
          {
            "model": "popularity",
            "segment": "active_frequent",
            "metrics": {
              "map_at_12": 0.0229,
              "recall_at_12": 0.0716,
              "coverage": 0.006,
              "repurchase_share": 0.2757,
              "lift_vs_popularity_map": 1.0,
              "customers_evaluated": 723
            }
          },
          {
            "model": "age_band_popularity",
            "segment": "active_frequent",
            "metrics": {
              "map_at_12": 0.028,
              "recall_at_12": 0.0735,
              "coverage": 0.0205,
              "repurchase_share": 0.2802,
              "lift_vs_popularity_map": 1.2222,
              "customers_evaluated": 723
            }
          },
          "... (18 more)"
        ]
      },
      "... (1 more)"
    ],
    "a10": {
      "status": "ok",
      "fired": false,
      "blend_map_at_12": 0.024655,
      "popularity_map_at_12": 0.02309,
      "segments_below_popularity": 3,
      "evidence": [
        {
          "breakdown": "activity_level",
          "segment": "lapsed",
          "customers": 56,
          "map_at_12": 0.009517,
          "lift_vs_popularity_map": 0.3102
        },
        {
          "breakdown": "age_band",
          "segment": "55+",
          "customers": 166,
          "map_at_12": 0.018867,
          "lift_vs_popularity_map": 0.4999
        },
        "... (1 more)"
      ],
      "alerts": []
    },
    "caveat": "These figures come from a small synthetic sample, not the full H&M data. Recommendation quality is measured offline on one short past window, so small differences are noise."
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "These figures come from a small synthetic sample, not the full H&M data.",
      "Segment rows overlap or are separate views, so do not add them up; use the total row instead.",
      "Recommendation quality is measured offline on one short past window, so small differences are noise.",
      "Recommendations come from simple baseline methods such as best sellers and repeat purchases."
    ]
  }
}
```

### GET /api/reco/customers

12 deterministic sample customers (customers with a served list and at least 3 visits, ordered by md5 of the id). `customer` is the 8-character short id that the other reco endpoint accepts.

Example response for `GET /api/reco/customers` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "customers": [
      {
        "customer": "d7e4f9f9",
        "age_band": "25-34",
        "visits": 9
      },
      {
        "customer": "0b978552",
        "age_band": "<25",
        "visits": 38
      },
      "... (10 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "12 example customers with at least 3 visits, always the same ones. Customers are shown by the first 8 characters of their id."
    ]
  }
}
```

### GET /api/reco/customer/{prefix}

One customer's purchase aggregates (`get_customer_profile`) and top-12 recommendations with attributes and reason (`recommend_for_customer`). `{prefix}` is the 8-character short id (lower-case hex; unknown -> 404, ambiguous -> 400). No purchase lines are returned.

Example response for `GET /api/reco/customer/d7e4f9f9` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "customer": "d7e4f9f9",
    "attributes": {
      "age_band": "25-34",
      "club_member_status": "ACTIVE",
      "fashion_news_frequency": "NONE"
    },
    "purchases": {
      "first_purchase_date": "2019-04-05",
      "last_purchase_date": "2020-06-07",
      "days_since_last_purchase": 107,
      "visits": 9,
      "lines": 16,
      "sales": 0.555,
      "sales_unit": "price index"
    },
    "preferred_channel": "store",
    "channels": [
      {
        "sales_channel": "Online",
        "visits": 1,
        "lines": 1,
        "sales": 0.0223,
        "visit_share": 0.1111
      },
      {
        "sales_channel": "Store",
        "visits": 8,
        "lines": 15,
        "sales": 0.5326,
        "visit_share": 0.8889
      }
    ],
    "flags": {
      "is_new_customer_reportable": true,
      "is_active": false,
      "active_window_days": 90,
      "is_lapsed": false,
      "lapsed_window_days": 180
    },
    "top": {
      "top_product_groups": [
        {
          "value": "Garment Upper body",
          "sales": 0.3548,
          "sales_share": 0.6393,
          "lines": 9
        },
        {
          "value": "Garment Lower body",
          "sales": 0.1482,
          "sales_share": 0.2671,
          "lines": 4
        },
        "... (1 more)"
      ],
      "top_index_groups": [
        {
          "value": "Menswear",
          "sales": 0.4285,
          "sales_share": 0.7721,
          "lines": 11
        },
        {
          "value": "Sport",
          "sales": 0.0724,
          "sales_share": 0.1304,
          "lines": 3
        },
        "... (1 more)"
      ],
      "top_colour_groups": [
        {
          "value": "Black",
          "sales": 0.3923,
          "sales_share": 0.7069,
          "lines": 9
        },
        {
          "value": "White",
          "sales": 0.0435,
          "sales_share": 0.0784,
          "lines": 2
        },
        "... (1 more)"
      ]
    },
    "recommendations": {
      "model": "blend",
      "run_id": "serving_2020-09-22",
      "k": 12,
      "items": [
        {
          "rank": 1,
          "article_id": "0641454001",
          "product_name": "Finn socks",
          "product_type": "Socks",
          "product_group": "Socks & Tights",
          "index_group": "Menswear",
          "colour_group": "Red",
          "department": "Mens Hosiery",
          "reason": "repurchase",
          "reason_detail": "the customer's own earlier articles, recency-weighted",
          "score": 0.174031
        },
        {
          "rank": 2,
          "article_id": "0956766002",
          "product_name": "Oskar sport leggings",
          "product_type": "Sport leggings",
          "product_group": "Garment Lower body",
          "index_group": "Sport",
          "colour_group": "Pink",
          "department": "Sport Bottoms",
          "reason": "repurchase",
          "reason_detail": "the customer's own earlier articles, recency-weighted",
          "score": 0.14472
        },
        "... (10 more)"
      ]
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Store and online are read from a channel code that is assumed and not confirmed yet.",
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Recommendations come from simple baseline methods such as best sellers and repeat purchases.",
      "Customers whose first purchase is before the reporting start are not counted as new, as earlier history is missing."
    ]
  }
}
```

### GET /api/platform

Platform tab in one call: dbt lineage graph (nodes with layer, kind, tags, domain, materialisation; edges), dbt test results (counts by status, failing list, last run time), data-definition coverage, data manifest (file names, row counts, date range, 12-character hash prefixes), tool inventory, golden-question counts per file, search index status. Sections are null or `present: false` when their file is missing (see `meta.caveats`).

Example response for `GET /api/platform` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "lineage": {
      "nodes": [
        {
          "id": "model.fdp.dim_article",
          "label": "dim_article",
          "resource_type": "model",
          "layer": "gold",
          "kind": "dim",
          "tags": [
            "gold"
          ],
          "domain": null,
          "materialized": "table",
          "schema": "gold"
        },
        {
          "id": "model.fdp.dim_customer",
          "label": "dim_customer",
          "resource_type": "model",
          "layer": "gold",
          "kind": "dim",
          "tags": [
            "gold"
          ],
          "domain": null,
          "materialized": "table",
          "schema": "gold"
        },
        "... (36 more)"
      ],
      "edges": [
        {
          "source": "model.fdp.articles",
          "target": "model.fdp.dim_article"
        },
        {
          "source": "model.fdp.articles",
          "target": "model.fdp.mart_product_data_status"
        },
        "... (56 more)"
      ],
      "counts": {
        "source": 6,
        "gold": 26,
        "silver": 3,
        "seed": 3
      }
    },
    "tests": {
      "generated_at": "2026-12-07T04:37:59.449672Z",
      "elapsed_seconds": 16.772802114486694,
      "command": "build",
      "by_status": {
        "success": 29,
        "pass": 307
      },
      "tests": {
        "total": 307,
        "by_status": {
          "pass": 307
        }
      },
      "failing": [],
      "failing_count": 0,
      "warnings": [],
      "warnings_count": 0
    },
    "definitions": {
      "source": "scripts/check_definitions.py",
      "models_in_scope": 28,
      "columns_in_scope": 293,
      "checks": 907,
      "gaps": 0,
      "coverage_pct": 100.0,
      "first_gaps": [],
      "manifest_generated_at": "2026-12-07T04:37:37.018032Z"
    },
    "data_manifest": {
      "source": "warehouse/data/sample/sample_manifest.json",
      "synthetic": true,
      "contains_real_hm_data": false,
      "generator": "scripts/make_sample.py",
      "date_range": {
        "min": "2018-09-20",
        "max": "2020-09-22",
        "as_of": "2020-09-22"
      },
      "row_counts": {
        "transactions": 195349,
        "customers": 5000,
        "articles": 2000
      },
      "files": [
        {
          "file": "transactions.parquet",
          "rows": 195349,
          "bytes": 1068502,
          "hash_prefix": "78fc47d1fa24"
        },
        {
          "file": "customers.parquet",
          "rows": 5000,
          "bytes": 207362,
          "hash_prefix": "d7bf210ce77a"
        },
        "... (1 more)"
      ]
    },
    "tools": [
      {
        "name": "list_metrics",
        "description": "Catalog of metrics and dimensions of a domain:"
      },
      {
        "name": "list_periods",
        "description": "Reporting periods that exist:"
      },
      "... (18 more)"
    ],
    "golden_questions": {
      "files": [
        {
          "file": "evals/analytics/golden_questions.yml",
          "area": "analytics",
          "questions": 46
        },
        {
          "file": "evals/customer/golden_questions.yml",
          "area": "customer",
          "questions": 52
        },
        "... (5 more)"
      ],
      "total": 376
    },
    "index": {
      "present": true,
      "built_at": "2026-12-07T03:47:14Z",
      "embedding_backend": "fastembed",
      "embedding_model": "BAAI/bge-small-en-v1.5",
      "corpora": {
        "business": {
          "count": 559,
          "built_at": "2026-12-07T03:47:14Z",
          "embedding_backend": "fastembed"
        },
        "products": {
          "count": 2000,
          "built_at": "2026-12-07T03:47:14Z",
          "embedding_backend": "fastembed"
        }
      }
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": []
  }
}
```

### GET /api/catalog

Semantic catalog: every metric (id, label, formula, depends_on, additivity, status, description, unit, domain), dimensions, business rules (BR ids with status, `confirmed`, value) and glossary terms. Draft metrics are included here, with their `status`.

Example response for `GET /api/catalog` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "metrics": [
      {
        "id": "active_customers",
        "domain": "customer",
        "label": "Active customers",
        "kind": "period_base",
        "formula": "COUNT(DISTINCT transactions.customer_id)",
        "depends_on": [
          "silver.transactions.customer_id",
          "silver.transactions.t_dat"
        ],
        "additivity": "non_additive",
        "status": "certified",
        "description": "Distinct customers with at least one purchase in the period (BR02, period flavour). Same definition as the sales domain. Adds up across t...",
        "unit": "customers",
        "owner": "analytics",
        "percent": false,
        "numerator": null,
        "denominator": null
      },
      {
        "id": "new_customers",
        "domain": "customer",
        "label": "New customers",
        "kind": "period_base",
        "formula": "COUNT(DISTINCT customer_id) WHERE first purchase date in the period AND first purchase date >= new_customer_start_date",
        "depends_on": [
          "silver.transactions.customer_id",
          "silver.transactions.t_dat"
        ],
        "additivity": "additive",
        "status": "certified",
        "description": "Customers whose first purchase seen in the data falls in the period and is reportable (on or after 2019-03-01, BR03). A customer is new o...",
        "unit": "customers",
        "owner": "analytics",
        "percent": false,
        "numerator": null,
        "denominator": null
      },
      "... (39 more)"
    ],
    "dimensions": [
      {
        "id": "age_band",
        "domain": "customer",
        "label": "Age band",
        "values": [
          "<25",
          "25-34",
          "... (4 more)"
        ],
        "synonyms": [
          "age",
          "age group",
          "... (1 more)"
        ],
        "depends_on": [
          "silver.customers.age_band"
        ],
        "in_daily_mart": true,
        "description": "Customer age band (BR07); null age is Unknown."
      },
      {
        "id": "club_member_status",
        "domain": "customer",
        "label": "Club member status",
        "values": [
          "ACTIVE",
          "PRE-CREATE",
          "... (2 more)"
        ],
        "synonyms": [
          "club",
          "club member",
          "... (2 more)"
        ],
        "depends_on": [
          "silver.customers.club_member_status"
        ],
        "in_daily_mart": true,
        "description": "Customer club status: ACTIVE, PRE-CREATE, LEFT CLUB; (unknown) when missing."
      },
      "... (19 more)"
    ],
    "rules": [
      {
        "id": "BR01",
        "name": "Sales definition",
        "rule": "Sales is gross sales in price index; net sales is not available and the agent must say so.",
        "value": {
          "measure": "gross_sales_price_index",
          "net_sales_available": false
        },
        "why": "No discount or return fields exist in the data (data limitation).",
        "status": "approved",
        "confirmed": null,
        "confirm_with": "",
        "used_by": [
          "sales",
          "sales_per_customer",
          "... (4 more)"
        ]
      },
      {
        "id": "BR02",
        "name": "Active customer window",
        "rule": "Active in a period means at least one purchase in that period; rolling active means a purchase in the last N days before the period end.",
        "value": {
          "days": 90
        },
        "why": "Fashion purchase cycle; 30 days is too short for most customers.",
        "status": "approved",
        "confirmed": null,
        "confirm_with": "",
        "used_by": [
          "active_customers",
          "active_customers_90d",
          "... (5 more)"
        ]
      },
      "... (10 more)"
    ],
    "glossary": [
      {
        "id": "visit",
        "term": "Visit",
        "definition": "One customer on one day in one sales channel. There is no basket or receipt id, so a visit is the closest proxy for a shopping trip.",
        "synonyms": [
          "shopping trip",
          "basket proxy"
        ],
        "metrics_using": [
          "visits",
          "items_per_visit",
          "... (1 more)"
        ],
        "rule_refs": [
          "BR04"
        ]
      },
      {
        "id": "active_customer",
        "term": "Active customer",
        "definition": "A customer with at least one purchase in the reporting period. Not additive across periods or segments.",
        "synonyms": [
          "buyer",
          "purchasing customer"
        ],
        "metrics_using": [
          "active_customers",
          "repeat_rate",
          "... (1 more)"
        ],
        "rule_refs": [
          "BR02"
        ]
      },
      "... (33 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Store and online are read from a channel code that is assumed and not confirmed yet."
    ]
  }
}
```

### GET /api/catalog/lineage/{domain}/{metric}

Lineage chain of one metric: metric -> mart column -> gold models -> silver columns -> source file and column (from `warehouse/dbt/target/manifest.json` and the data definitions' `meta.source_column`). 404 for an unknown domain or metric.

Example response for `GET /api/catalog/lineage/sales/online_share` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "metric": {
      "id": "online_share",
      "domain": "sales",
      "label": "Online share of sales",
      "kind": "period_ratio",
      "formula": "online_sales / sales",
      "depends_on": [
        "silver.transactions.price",
        "silver.transactions.sales_channel"
      ],
      "additivity": "ratio",
      "status": "certified",
      "description": "Online sales divided by sales, both in price index (BR01). Depends on the channel mapping 2=Online, assumed and unconfirmed (BR05); say s...",
      "unit": "%",
      "owner": "analytics",
      "percent": true,
      "numerator": "online_sales",
      "denominator": "sales"
    },
    "components": [
      {
        "metric": "online_sales",
        "mart_table": "gold.mart_sales_metrics_period",
        "mart_column": "online_sales",
        "daily_table": "gold.mart_sales_metrics_daily",
        "daily_column": null
      },
      {
        "metric": "sales",
        "mart_table": "gold.mart_sales_metrics_period",
        "mart_column": "sales",
        "daily_table": "gold.mart_sales_metrics_daily",
        "daily_column": "sales"
      }
    ],
    "gold_models": [
      {
        "name": "dim_article",
        "schema": "gold",
        "materialized": "table",
        "description": "Silver articles plus first sale from fact_sales_line (BR08 launch date). Never-sold articles stay with NULL first sale."
      },
      {
        "name": "dim_customer",
        "schema": "gold",
        "materialized": "table",
        "description": "Silver customers plus purchase history from fact_sales_line. Flags, not filters: customers who never bought stay in the table with a NULL..."
      },
      "... (3 more)"
    ],
    "silver_columns": [
      {
        "column": "silver.transactions.price",
        "business_name": "Unit price (scaled index)",
        "definition": "Scaled price of one unit sold. Not real currency.",
        "source": {
          "source": "hm.transactions",
          "file": "transactions.parquet",
          "column": "price"
        }
      },
      {
        "column": "silver.transactions.sales_channel",
        "business_name": "Sales channel",
        "definition": "Store or Online, mapped from sales_channel_id through the seed ref_sales_channel.",
        "source": {
          "source": "hm.transactions",
          "file": "transactions.parquet",
          "column": "sales_channel_id"
        }
      }
    ],
    "chain": [
      "metric sales.online_share",
      "mart gold.mart_sales_metrics_period.online_sales",
      "... (10 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Lineage comes from the last data build, generated 2026-12-07T10:12:17.858694Z, and the metric definitions."
    ]
  }
}
```

### GET /api/questions/trees

The question trees (id, question, root metric, branches with their questions, stop rule). `runnable` is false when `analyze_rca` cannot run on the tree's domain (reco).

Example response for `GET /api/questions/trees` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "trees": [
      {
        "id": "where_reco_underperforms",
        "question": "Where does the recommendation model underperform the popularity baseline within one evaluation run?",
        "root_metric": "lift_vs_popularity_map",
        "domain": "reco",
        "decompose": [],
        "branches": [
          {
            "by": "age_band",
            "question": "Which age band has the lowest lift vs popularity?"
          },
          {
            "by": "activity_level",
            "question": "Which activity level (new, lapsed, active_light, active_frequent) has the lowest lift?"
          },
          "... (1 more)"
        ],
        "stop_when": "a segment has a lift below 1 (worse than popularity) and holds at least 20% of the evaluated customers, or depth reaches 2",
        "runnable": false,
        "reason": "domain 'reco' has no daily grain: analyze_rca does not run on it"
      },
      {
        "id": "why_active_customers_changed",
        "question": "Why did the number of active customers change between two periods?",
        "root_metric": "active_customers",
        "domain": "sales",
        "decompose": [],
        "branches": [
          {
            "by": "sales_channel",
            "question": "Did stores or online lose (or gain) buyers?"
          },
          {
            "by": "age_band",
            "question": "Which age band changed most?"
          },
          "... (2 more)"
        ],
        "stop_when": "a branch explains at least 80% of the change, or depth reaches 3",
        "runnable": true,
        "reason": null
      },
      "... (4 more)"
    ]
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Question trees are descriptive: they show which segments moved, not why."
    ]
  }
}
```

### GET /api/questions/run

Runs `analyze_rca` along a question tree and returns, per branch (dimension), the top drivers with their `explains_pct`, plus the KPI split and drill-down when the tool provides them. The tool's caveats are in `meta.caveats`. Descriptive, not causal.

| Parameter | Required | Meaning |
|---|---|---|
| `tree` | yes | Tree id from `/api/questions/trees` |
| `p1` | no | Base period label; default the second-to-last complete period |
| `p2` | no | Comparison period label; default the last complete period |
| `period_type` | no (week) | `week` or `month` |

Example response for `GET /api/questions/run?tree=why_sales_changed` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "tree": {
      "id": "why_sales_changed",
      "question": "Why did sales change between two periods?",
      "root_metric": "sales",
      "domain": "sales",
      "decompose": [
        "active_customers",
        "visits_per_customer",
        "... (2 more)"
      ],
      "branches": [
        {
          "by": "sales_channel",
          "question": "Did the change come from stores or online?"
        },
        {
          "by": "index_group",
          "question": "Which index group drove it?"
        },
        "... (2 more)"
      ],
      "stop_when": "a branch explains at least 80% of the change, or depth reaches 3",
      "runnable": true,
      "reason": null
    },
    "domain": "sales",
    "metric": "sales",
    "period_type": "week",
    "p1": {
      "period": "2020-W37",
      "period_start": "2020-09-07",
      "period_end": "2020-09-13"
    },
    "p2": {
      "period": "2020-W38",
      "period_start": "2020-09-14",
      "period_end": "2020-09-20"
    },
    "total_change": {
      "p1": 78.10116243,
      "p2": 72.97090072,
      "abs": -5.13026171,
      "pct": -6.57
    },
    "branches": [
      {
        "dimension": "sales_channel",
        "kind": "contribution",
        "exact": true,
        "top_drivers": [
          {
            "value": "Online",
            "p1": 25.142674,
            "p2": 22.448102,
            "change": -2.694572,
            "explains_pct": 52.52
          },
          {
            "value": "Store",
            "p1": 52.958488,
            "p2": 50.522799,
            "change": -2.43569,
            "explains_pct": 47.48
          }
        ],
        "explains_pct": 52.52,
        "explains_top3_pct": 100.0,
        "sum_contributions": 1.0,
        "residual": 0.0,
        "question": "Did the change come from stores or online?"
      },
      {
        "dimension": "index_group",
        "kind": "contribution",
        "exact": true,
        "top_drivers": [
          {
            "value": "Sport",
            "p1": 10.690189,
            "p2": 9.109386,
            "change": -1.580803,
            "explains_pct": 30.81
          },
          {
            "value": "Ladieswear",
            "p1": 34.715523,
            "p2": 33.246229,
            "change": -1.469295,
            "explains_pct": 28.64
          },
          "... (3 more)"
        ],
        "explains_pct": 30.81,
        "explains_top3_pct": 83.69,
        "sum_contributions": 1.0,
        "residual": -0.0,
        "question": "Which index group drove it?"
      },
      "... (2 more)"
    ],
    "kpi_split": {
      "applicable": true,
      "method": "LMDI (logarithmic-mean Divisia): exact, contributions add up to the change",
      "identity": "sales = active_customers x visits_per_customer x items_per_visit x avg_item_price",
      "change": -5.13026171,
      "sum_contributions": -5.13026171,
      "residual": 0.0,
      "drivers": [
        {
          "driver": "items_per_visit",
          "p1": 2.25022831,
          "p2": 2.12580944,
          "pct_change": -5.53,
          "contribution": -4.29476501,
          "explains_pct": 83.71
        },
        {
          "driver": "active_customers",
          "p1": 824.0,
          "p2": 813.0,
          "pct_change": -1.33,
          "contribution": -1.01477013,
          "explains_pct": 19.78
        },
        "... (2 more)"
      ]
    },
    "drilldown": [
      {
        "depth": 1,
        "dimension": "sales_channel",
        "scope": {},
        "scope_change": -5.130262,
        "top_drivers": [
          {
            "value": "Online",
            "p1": 25.142674,
            "p2": 22.448102,
            "change": -2.694572,
            "explains_pct": 52.52
          },
          {
            "value": "Store",
            "p1": 52.958488,
            "p2": 50.522799,
            "change": -2.43569,
            "explains_pct": 47.48
          }
        ],
        "explains_pct": 52.52,
        "residual": 0.0,
        "explains_total_pct": 52.52,
        "segments_offset": false,
        "summary": "top driver sales_channel=Online explains 52.5% of the net change",
        "untied_residual": 0.0
      },
      {
        "depth": 2,
        "dimension": "index_group",
        "scope": {
          "sales_channel": "Online"
        },
        "scope_change": -2.694572,
        "top_drivers": [
          {
            "value": "Divided",
            "p1": 5.442557,
            "p2": 4.332418,
            "change": -1.110139,
            "explains_pct": 41.2
          },
          {
            "value": "Sport",
            "p1": 4.316921,
            "p2": 3.472159,
            "change": -0.844763,
            "explains_pct": 31.35
          },
          "... (1 more)"
        ],
        "explains_pct": 41.2,
        "residual": 0.0,
        "explains_total_pct": 21.64,
        "segments_offset": false,
        "summary": "top driver index_group=Divided explains 41.2% of the net change"
      },
      "... (1 more)"
    ],
    "skipped_dimensions": [],
    "stopped_because": "depth reached 3 (stop rule)",
    "metric_info": {
      "id": "sales",
      "label": "Sales (price index)",
      "unit": "price index",
      "additivity": "additive",
      "status": "certified"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Store and online are read from a channel code that is assumed and not confirmed yet.",
      "Sales are shown as a price index, not in currency, and are gross: net sales are not available.",
      "Descriptive attribution, not causal: it says which segments moved, not why."
    ]
  }
}
```

### GET /api/reports

Review-desk list: front-matter summary with status and the STATIC pre-check summary (no tool re-run). `review_enabled` says whether the review button may be shown.

Example response for `GET /api/reports` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "reports": [
      {
        "file": "2026-12-07-assortment-review-2020-08.md",
        "title": "Assortment review: concentration of sales in the top-percentile articles, 2020-08 versus 2020-07",
        "skill": "analysis-assortment-review",
        "status": "draft",
        "created": "2026-12-07",
        "precheck": {
          "ok": true,
          "errors": 0,
          "warnings": 0,
          "summary": "PASS: 0 error(s), 0 warning(s), 0 evidence entries checked statically"
        }
      },
      {
        "file": "2026-12-07-customer-cohort-review-2020-08.md",
        "title": "Customer cohort review: new and returning customers, 2020-08 versus 2020-07",
        "skill": "analysis-customer-cohort-review",
        "status": "draft",
        "created": "2026-12-07",
        "precheck": {
          "ok": true,
          "errors": 0,
          "warnings": 0,
          "summary": "PASS: 0 error(s), 0 warning(s), 0 evidence entries checked statically"
        }
      },
      "... (4 more)"
    ],
    "review_enabled": false
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "The checks shown here were not re-run; open a report to re-run them.",
      "Marking a report as reviewed is a visible check, not a security control: anyone with access to the files can still edit a report."
    ]
  }
}
```

### GET /api/reports/{name}

One report: front matter (without evidence), `evidence` (the trace behind each number), the raw Markdown `body`, and a pre-check re-run just now against the warehouse. `{name}` is the file name (with or without `.md`).

Example response for `GET /api/reports/2026-12-07-assortment-review-2020-08.md` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "file": "2026-12-07-assortment-review-2020-08.md",
    "front_matter": {
      "title": "Assortment review: concentration of sales in the top-percentile articles, 2020-08 versus 2020-07",
      "question": "Did sales become more or less concentrated in a few articles in 2020-08 than in 2020-07, and is the range shrinking?",
      "skill": "analysis-assortment-review",
      "created": "2026-12-07",
      "data_through": "2020-09-22",
      "generated_by": "analysis workflow (analysis-assortment-review)",
      "status": "draft",
      "reviewer": null
    },
    "evidence": [
      {
        "id": "E1",
        "tool": "query_metrics",
        "args": {
          "metrics": [
            "sales",
            "articles_sold",
            "... (3 more)"
          ],
          "period_type": "month",
          "periods": [
            "2020-07",
            "2020-08"
          ],
          "domain": "product"
        },
        "path": "data[period=2020-07].metrics.top1pct_concentration",
        "value": 0.13267717,
        "display": "13.3%",
        "scale": 100,
        "tolerance": 0.0005
      },
      {
        "id": "E2",
        "tool": "query_metrics",
        "args": {
          "metrics": [
            "sales",
            "articles_sold",
            "... (3 more)"
          ],
          "period_type": "month",
          "periods": [
            "2020-07",
            "2020-08"
          ],
          "domain": "product"
        },
        "path": "data[period=2020-08].metrics.top1pct_concentration",
        "value": 0.12565629,
        "display": "12.6%",
        "scale": 100,
        "tolerance": 0.0005
      },
      "... (16 more)"
    ],
    "body": "\n# Assortment review: concentration of sales in the top-percentile articles, 2020-08 versus 2020-07\n\n## Summary\n- The share of sales made...",
    "precheck": {
      "ok": true,
      "errors": [],
      "warnings": [],
      "evidence_checked": 18,
      "reran": true,
      "summary": "PASS: 0 error(s), 0 warning(s), 18 evidence entries re-run"
    },
    "review_enabled": false
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "The checks were re-run just now against the data.",
      "Marking a report as reviewed is a visible check, not a security control: anyone with access to the files can still edit a report."
    ]
  }
}
```

### POST /api/reports/{name}/review

A HUMAN action: moves a report to its next status (draft -> reviewed -> published) with `fdp_mcp.reports.set_status`. Disabled unless the environment sets `FDP_PORTAL_ALLOW_REVIEW=1`: otherwise 403 `review_disabled` with an explanation. The control is a tripwire, not a security boundary: it records the reviewer's name, time and a content hash, and publishing needs a passing pre-check with the evidence re-run, but anyone with file access can edit the file. Agent-like names are refused (400).

| Parameter | Required | Meaning |
|---|---|---|
| `body.reviewer` | yes | Reviewer's name (1 to 80 characters), JSON body `{"reviewer": "Jane Doe"}` |

Example response (illustrative; the real tool output is in your portal):

```json
{
  "data": {
    "file": "2026-12-07-data-health-2020-09-22.md",
    "previous_status": "draft",
    "status": "reviewed",
    "reviewer": "Jane Doe",
    "precheck": {
      "ok": true,
      "errors": [],
      "warnings": [],
      "evidence_checked": 0,
      "reran": false,
      "summary": "PASS: 0 error(s), 0 warning(s), 0 evidence entries checked statically"
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "Marking a report as reviewed is a visible check, not a security control: anyone with access to the files can still edit a report."
    ]
  }
}
```

### GET /api/alerts

Rule-based alerts (`list_alerts`) as of the frozen as-of date, or of a replay date. `rules` shows the status of each rule A1, A2, A5, A8, A9, A10; `alerts[].rule` / `severity` / `title` / `evidence` / `cause` / `action`. A1 (data age) gives one alert per source table (`id` `A1:<source>`); the domains whose status marts list that source are in `evidence.domains`.

| Parameter | Required | Meaning |
|---|---|---|
| `as_of` | no (frozen as-of) | ISO date between the start and the end of the data; otherwise 400 |
| `lookback_weeks` | no (8) | 1 to 52 |

Example response for `GET /api/alerts` (lists cut to 2 items, aggregates only):

```json
{
  "data": {
    "as_of_date": "2020-09-22",
    "data_as_of_date": "2020-09-22",
    "clock": "frozen: alerts are evaluated as of as_of_date, not today",
    "lookback_weeks": 8,
    "alerts": [
      {
        "id": "A1:customers",
        "rule": "A1",
        "severity": "info",
        "title": "customers: data through 2020-09-22 (frozen clock, 0 days behind as_of_date 2020-09-22)",
        "evidence": {
          "domains": ["customer", "product", "sales"],
          "source": "customers",
          "latest_at": "2020-09-22",
          "as_of_date": "2020-09-22",
          "age_days": 0,
          "row_count": 5000
        },
        "cause": "The platform clock is frozen at as_of_date (the data is a static snapshot): 'today' always means 2020-09-22.",
        "action": "None needed."
      },
      {
        "id": "A1:transactions",
        "rule": "A1",
        "severity": "info",
        "title": "transactions: data through 2020-09-22 (frozen clock, 0 days behind as_of_date 2020-09-22)",
        "evidence": {
          "domains": ["customer", "product", "sales"],
          "source": "transactions",
          "latest_at": "2020-09-22",
          "as_of_date": "2020-09-22",
          "age_days": 0,
          "row_count": 195349
        },
        "cause": "The platform clock is frozen at as_of_date (the data is a static snapshot): 'today' always means 2020-09-22.",
        "action": "None needed."
      },
      "... (2 more)"
    ],
    "rules": {
      "A1": {
        "status": "ok",
        "alerts": 3
      },
      "A2": {
        "status": "ok",
        "alerts": 0,
        "nodes": 336,
        "by_status": {
          "success": 29,
          "pass": 307
        }
      },
      "A5": {
        "status": "ok",
        "alerts": 0,
        "metrics_scanned": [
          "sales.sales",
          "sales.units",
          "... (2 more)"
        ],
        "lookback_weeks": 8
      },
      "A8": {
        "status": "ok",
        "alerts": 0,
        "metrics_scanned": [
          "sales.sales",
          "sales.units"
        ],
        "anomalies_found": 0,
        "reported": 0,
        "window_days": 28,
        "min_observations": 14,
        "series_capped_at_data_end": []
      },
      "A9": {
        "status": "ok",
        "alerts": 1,
        "metrics_scanned": [
          "sales.online_share"
        ],
        "lookback_weeks": 8
      },
      "A10": {
        "status": "ok",
        "alerts": 0,
        "run_id": "eval_2020-09-15_2020-09-22",
        "evaluation_period": "2020-09-16..2020-09-22 (cutoff 2020-09-15)",
        "blend_map_at_12": 0.024655,
        "popularity_map_at_12": 0.02309,
        "fired": false,
        "segments_below_popularity": 3,
        "evidence": [
          {
            "breakdown": "activity_level",
            "segment": "lapsed",
            "customers": 56,
            "map_at_12": 0.009517,
            "lift_vs_popularity_map": 0.3102
          },
          {
            "breakdown": "age_band",
            "segment": "55+",
            "customers": 166,
            "map_at_12": 0.018867,
            "lift_vs_popularity_map": 0.4999
          },
          "... (1 more)"
        ]
      }
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "The data is a fixed snapshot, so today always means the as-of date."
    ]
  }
}
```

### POST /api/ask

Optional Ask AI (docs/design.md section 11). Only when `GET /api/status` says `ask_ai.configured`; otherwise 404 `ask_not_configured` and the front end hides the tab. 429 when the daily limit is reached. At most 8 tool steps, certified metrics only, aggregates only.

| Parameter | Required | Meaning |
|---|---|---|
| `body.question` | yes | 1 to 2000 characters, JSON body `{"question": "..."}` |

Example response (illustrative; the real tool output is in your portal):

```json
{
  "data": {
    "answer": "Online share of sales was 30.8% in 2020-W38 ... (channel mapping is assumed, BR05).",
    "tools_called": [
      {
        "name": "query_metrics",
        "args": {
          "metrics": [
            "online_share"
          ],
          "period_type": "week",
          "periods": [
            "2020-W38"
          ]
        },
        "error": false
      }
    ],
    "steps": 2,
    "model": "claude-sonnet-5-5",
    "stopped": "end_turn",
    "truncated": false,
    "usage": {
      "input_tokens": 3210,
      "output_tokens": 180
    },
    "latency_s": 4.2,
    "status": {
      "configured": true,
      "model": "claude-sonnet-5-5",
      "daily_limit": 50,
      "used_today": 1
    }
  },
  "meta": {
    "data_through": "2020-09-22",
    "as_of_date": "2020-09-22",
    "target": "sample",
    "synthetic": true,
    "caveats": [
      "The answer was written by an AI model from certified tool results; check the tools called."
    ]
  }
}
```
