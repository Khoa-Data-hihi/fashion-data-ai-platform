# Question board (`#/question-board`, `?tree=&period_type=&p1=&p2=`) (v0.2)

- **Who / question:** an analyst or merchandiser: "Why did this number change between two periods, and where?"
- **Headline rule:** metric label + direction + size (`total_change.pct`, or `change_points` for % metrics) + periods; then the largest KPI-split driver by `|explains_pct|`, or, when no split applies, the branch whose top segment explains the most.
- **Layout:** question picker (radio cards) and period fields; question title; 3 tiles (base, comparison, change); proof = KPI-split waterfall (`.grid-main`) with a side card "Largest segment per branch" (links jump to the branch card); one card per branch with its contribution chart; exact tables and drill-down in `UI.details`; skipped dimensions card; "How to read this page" collapsed.
- **Numbers and API source:** `GET /api/questions/trees`, `GET /api/questions/run`. Caveats: `meta.caveats` unchanged via `ctx.setMeta` (Data notes). No maths beyond picking the largest driver.
- **Words:** metric ids in backend sentences (`stopped_because`, skipped reasons) are replaced by the metric label on the client; `analyze_rca` reads "the change analysis".
- **States:** invalid period label (inline error); API error with Retry; non-runnable tree disabled with its reason; no branches.
- **Screenshots:** `var/screenshots/redesign-question-board-1280.png`, `-390.png`.
