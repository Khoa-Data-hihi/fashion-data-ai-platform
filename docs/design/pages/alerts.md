# Alerts (`#/alerts`, `?as_of=YYYY-MM-DD`) (v0.2)

- **Who / question:** "What needs attention, where did it happen, and what do I do next?"
- **Headline rule:** "N alerts need attention as of D; the most severe is <severity>: <title>." (sorted critical first), or "No alert needs attention as of D; K of 6 rules were checked and stayed quiet."
- **Layout:** as-of date bar (Show alerts / Latest); 4 tiles (need attention, critical, warning, rules checked); one as-of statement line; one card per alert: severity, title, top-3 segment bar chart, suggested action, collapsed evidence and cause, and one action "Investigate P1 to P2 on the Question board"; rule status grid "What was checked"; recommendation check and info notices collapsed.
- **Numbers and API source:** `GET /api/alerts?as_of=`, `GET /api/questions/trees` (link target), `GET /api/catalog` (metric labels). Caveats via `ctx.setMeta`.
- **Words:** titles are shown as sent (the backend uses labels). Action and cause sentences still name `analyze_rca(...)`, rule codes and metric ids: the page rewrites them in words until the API sends plain sentences (backend need).
- **States:** bad date (API message inline, field marked invalid); API error with Retry; no alerts (empty state, rules still listed).
- **Screenshots:** `var/screenshots/redesign-alerts-1280.png`, `-390.png`.
