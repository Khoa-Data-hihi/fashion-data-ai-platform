# Semantic catalog (`#/semantic-catalog`, `?metric=domain.id`) (v0.2)

- **Who / question:** "What does this metric mean, how is it computed, which rules does it rest on, and where does it come from?"
- **Headline rule:** "All N metrics are certified" (or "C are certified and D are drafts", counts from `GET /api/status`) + "; K business rules still need confirmation (names)" (rules with `confirmed: false` or `status: proposed`).
- **Layout:** 4 tiles (certified metrics, rules to confirm, dimensions, glossary terms); one alert card for an assumed rule ending with "Review the business rules" (switches to that tab); tabs Metrics / Dimensions / Business rules / Glossary. Metric detail: definition, unit, additivity, ratio parts, owner, rules used by name; formula and source columns collapsed; lineage list.
- **Numbers and API source:** `GET /api/catalog`, `GET /api/status`, `GET /api/catalog/lineage/{domain}/{metric}`. Caveats via `ctx.setMeta`.
- **Words:** metric ids shown as labels; rule codes in definitions are dropped or replaced by the rule name. The rule code stays as a small reference next to the rule name in the Business rules tab, and the lineage list shows model and column names (both on purpose).
- **States:** no metric matches the search; no glossary match; lineage error.
- **Screenshots:** `var/screenshots/redesign-semantic-catalog-1280.png`, `-390.png`.
