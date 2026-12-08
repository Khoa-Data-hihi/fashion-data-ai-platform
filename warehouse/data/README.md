# data/

Where data lives on disk. Everything is local; no cloud, no Docker. Design: root docs/design.md section 2 ("Where the data is stored").
Git holds only code, config, `snapshot.json` and the synthetic sample. This folder contains no real rows in Git.

```mermaid
flowchart LR
    K[Kaggle competition] -->|fetch_data.py| L[warehouse/data/landing/hm/*.csv]
    L -->|convert| R[warehouse/data/raw/hm/*.parquet]
    R -->|dbt sources: views| W[(warehouse/db/fdp.duckdb<br/>silver, gold)]
    S[warehouse/data/sample/*.parquet<br/>synthetic] -->|target sample| W2[(warehouse/db/fdp_sample.duckdb)]
    W --> V[var/: rag, alerts, evals]
```

| Path | What | In Git? |
|---|---|---|
| `warehouse/data/landing/hm/` | Exact Kaggle download: 3 CSVs, no images | No |
| `warehouse/data/raw/hm/` | Same content as typed Parquet (bronze) | No |
| `warehouse/data/snapshot.json` | SHA-256 per CSV, row counts, date range (planned: phase 0 script output) | Yes |
| `warehouse/data/sample/` | Synthetic, H&M-shaped Parquet for CI and demos (planned: `make_sample.py`) | Yes |
| `warehouse/`, `var/` | DuckDB files and runtime outputs (outside this folder) | No |

## Rules
- Never commit, print or paste real H&M rows. Aggregates and synthetic data only.
- Landing and raw can be rebuilt from Kaggle; do not back them up.
- Data is downloaded with your own Kaggle key after accepting the competition rules; never redistribute it.
