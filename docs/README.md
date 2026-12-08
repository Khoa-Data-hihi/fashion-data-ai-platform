# docs/

Short map of the documentation folder. Design source of truth is the root [README](../README.md).

| Doc | What it is | Owner agent |
|---|---|---|
| [problem-statement.md](problem-statement.md) | Business context, KPI tree, data limits, users, and the question bank (what the platform can and cannot answer) | `business-analyst` |
| `playbooks/*.md` (later) | "What to do when X moves" guides, used as RAG corpus | `business-analyst` |
| `data-discovery.md`, `data-dictionary.md` | Profiling findings (sample only so far), generated data dictionary | `data-engineer`, `docs-writer` |
| [`domains/`](domains/sales.md) | Per-domain definitions, rules used, reconciliation and change log: `sales.md`, `customer.md`, `product.md`, `reco.md` (stub, Phase 5) | `semantic-steward`, `docs-writer` |
| `design/ui-guidelines.md` (later) | Portal design tokens and chart rules | `ui-ux-builder` |
| `adr/` (later) | Architecture decision records | `docs-writer` |

Question trees live in `../semantic/question_trees/` (content by `business-analyst`, structure validated by `semantic-steward`).

## Reading order
1. `problem-statement.md`: why the platform exists and what it can answer.
2. `../semantic/question_trees/`: how "why did it move?" is investigated.
3. `domains/<d>.md` for the meaning and change history of a domain, then the data dictionary; playbooks when they appear.
