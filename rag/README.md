# rag: two local search indexes

`rag/` builds two search indexes that run entirely on this machine: no vector database, no cloud storage, no paid API.
They back three MCP tools of `fdp_mcp`: `search_knowledge`, `search_articles` and `similar_articles`
(see [../mcp_server/README.md](../mcp_server/README.md)). Retrieval needs no `ANTHROPIC_API_KEY`.

## The two corpora

| Index | File | One row per | Used by |
|---|---|---|---|
| Business knowledge | `var/rag/business.parquet` | metric, glossary term, business rule (BR01..), question tree, doc section (`docs/domains/*.md`, `docs/data-discovery.md`, `docs/problem-statement.md`), playbook section (`docs/playbooks/*.md`, when present), problem-statement question row, dbt table or column definition (`warehouse/dbt/target/manifest.json`) | `search_knowledge` |
| Product catalogue | `var/rag/products.parquet` | article of `silver.articles` (name, type, groups, department, colour, perceived colour, `detail_desc`; `article_id` stays text) | `search_articles`, `similar_articles` |

Every business chunk keeps its `source` (relative path plus anchor, section or id) and its `kind`
(`metric | term | rule | tree | doc | playbook | question | column`), so an answer can cite it. The corpora hold definitions,
documents and article attributes only: no transaction rows, no customer rows, no images. A missing or half-written input
(a playbook still being drafted, no dbt manifest yet) is skipped, never an error.

`var/rag/meta.json` records, per corpus and overall: counts (business: by kind), the corpus hash, the embedding backend and
model, `built_at`, the code version, and how many rows were reused or embedded in the last build. `var/` is gitignored:
indexes are rebuilt, never committed.

## Flow

```mermaid
flowchart LR
    S[semantic/*.yml<br/>metrics, glossary, rules, trees] --> C[corpus.py<br/>chunks with source + kind]
    D[docs/*.md<br/>domains, playbooks, question bank] --> C
    M[dbt manifest.json<br/>column definitions] --> C
    W[(silver.articles<br/>DuckDB read-only)] --> P[corpus.py<br/>one document per article]
    C --> B[build_index.py]
    P --> B
    B --> E[embed.py<br/>fastembed bge-small, 384 dims]
    B --> T[tokenise for BM25]
    E --> F[(var/rag/*.parquet + meta.json)]
    T --> F
    F --> R[retriever.py<br/>BM25 + cosine + phrase, fused by RRF]
    R --> X[search.py<br/>search_knowledge, search_articles, similar_articles]
    X --> Q[MCP client]
```

The Parquet files hold the text, the attributes, a text hash and the 384-dimension embedding (a fixed-size `float32` list).
BM25 statistics are rebuilt in memory when an index is loaded (about a second on the sample); embeddings are used as a
NumPy matrix, so cosine similarity is one matrix-vector product.

## How the fusion works

Each query produces up to three ranked lists over the same documents:

1. BM25 over the tokenised text (`rank_bm25`; lower-cased words, a few stop words removed);
2. cosine similarity between the query embedding and every document embedding (skipped when the backend is `none`);
3. for queries of two or more words, the documents that contain the words together, in order, ranked by their BM25 score.

Reciprocal-rank fusion gives each document `sum over lists of 1 / (60 + rank)`; ranks start at 1 and a document absent from a
list adds nothing. Scores of different kinds (BM25 is unbounded, cosine is 0..1) never mix; only ranks do.

Worked example, real numbers from the query "what does active customer mean" (words kept: `active customer`):

| Document | BM25 rank | Cosine rank | Phrase rank | RRF score |
|---|---|---|---|---|
| glossary term `active_customer` | 3 | 1 | 3 | 1/63 + 1/61 + 1/63 = 0.04814 |
| glossary term `rolling_active_customer` | 1 | 3 | 1 | 1/61 + 1/63 + 1/61 = 0.04866 |
| rule `BR02` | 5 | 4 | 5 | 1/65 + 1/64 + 1/65 = 0.04639 |

Ranking by the fused score puts the rolling term, then the plain term, then BR02 first. Ties are broken by ascending id, so the
same query always returns the same order. Each result carries its components (`bm25`, `bm25_rank`, `cosine`, `cosine_rank`,
`phrase_rank`) so a surprising ranking can be explained. `similar_articles` is a plain cosine nearest-neighbour search on the stored
article embeddings (the article itself is excluded); `search_articles` applies exact filters first, then fuses.

## Rebuild

```bash
uv run python -m rag.build_index                       # both indexes
uv run python -m rag.build_index --only business       # after editing semantic/, docs/ or after dbt docs
uv run python -m rag.build_index --only products --db warehouse/db/fdp.duckdb
```

The build is incremental: a row whose text hash is unchanged keeps its stored embedding, so an edit to one doc section embeds one
chunk. A change to the chunking code (`CODE_VERSION` in `store.py`) or to the model forces a full re-embed. The tools compare the
current source with the stored corpus hash on every call and report `index_status: stale` with the rebuild command when they
differ (business: hash of the chunks; products: a row-hash fingerprint computed inside DuckDB). Output folder: `var/rag/`, or the
environment variable `FDP_RAG_DIR` (the tests use a temporary folder).

## Backend fallback

The embedding model (`BAAI/bge-small-en-v1.5` through `fastembed`, ONNX, CPU) is downloaded on first use. If it cannot be
loaded (no network, missing package, `FDP_RAG_BACKEND=none`) the build does not fail: it writes a BM25-only index and records
`embedding_backend: none` plus the reason in `meta.json`. The tools then say so in `index_status` and in `notes`
(keyword matching only: no synonyms or paraphrases), and `similar_articles` falls back to BM25 similarity on the article text.
Nothing is hidden or faked. Re-running the build with network access adds the embeddings.

## Limits

- The sample catalogue text is synthetic and short; semantic matching is best on descriptive queries ("linen summer dress").
- Embeddings capture wording, not sales: `similar_articles` means similar text and attributes, not bought together.
- No reranker and no query rewriting: the fusion is deliberately simple and inspectable.
- Snippets are at most 400 characters; long sections are split at about 1,200 characters.
- Everything is held in memory per process (one index load per file change).

## Expected size and time

Measured on the 2,000-article sample (CPU, other jobs running on the machine): 559 business chunks embedded in about 66 s, 2,000
articles in about 60 s (roughly 30 articles per second); the business Parquet is 1.4 MB and the product Parquet 3.8 MB.

Estimate for the real data (about 105,000 articles): embedding dominates, about 50 to 60 minutes on the same CPU for the first build
(a rebuild with unchanged text reuses every vector and takes seconds); `products.parquet` about 200 MB (embeddings alone: 105,000 x 384 x 4
bytes = 161 MB); about 0.5 GB of memory while loaded; BM25 construction about 10 s, a query well under a second.
The business index does not grow with the data. Run the first real build once, in the background, with `uv run python -m rag.build_index --only products`.
