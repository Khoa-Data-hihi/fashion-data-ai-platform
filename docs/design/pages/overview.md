# Overview page

- **Who / question:** anyone opening the portal. "How did the last complete week compare with the week before, and is anything wrong?"
- **Numbers (source `GET /api/overview`):** `kpis[]` (sales, units, visits, active_customers, online_share): `display`, `previous_display`, `change_display`, `direction`, periods, `note`; `sales_series.points` (26 weeks, line and sparkline); `open_alerts.count/top`; `freshness.statement`; `meta.caveats`.
- **Interactions:** chart data-table toggle; link to `#/alerts`. No global filters.
- **States:** shell skeleton; shell error (message, hint, Retry). Annotation markers are drawn only if the API returns `annotations` (it does not today); always labelled "annotation, not from the data".
- **Screenshot:** `var/screenshots/overview-1280.png`, `overview-390.png`.
- **Caveats:** sales are a price index (BR01); online share uses the assumed channel mapping (BR05); the running week is not shown. Tone colour follows direction (up = good), online share is neutral; arrow and sign always shown.
