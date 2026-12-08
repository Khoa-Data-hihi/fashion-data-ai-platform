# Customers page (v0.2)

- **Who / question:** CRM and marketing analysts. "How do customer segments differ, and do new customers come back?"
- **Headline rule:** in the age-band rows of the selected period, the segment with the most `active_customers` and the one with the highest `repeat_rate` (display strings from the API): "Life to date, the 25-34 age band had the most active customers (1,241), while 35-44 had the highest repeat rate (77.8%)." It follows the period toggle.
- **Layout:** period toggle (life to date / last complete month) > 4 tiles from the API `total` row (active customers, repeat rate, new customer share, omnichannel share with a "channel mapping assumed" note) > four segment bar cards (takeaway = largest segment; rates table in a "Rates per segment" details panel; the API channel sentence inline on preferred channel) > "What the rates mean" details > cohort heatmap card (takeaway = M1 retention of the largest complete cohort) > "How to read retention" details > footnote.
- **Numbers:** `GET /api/customers/segments`, `GET /api/customers/cohort`. Metric labels come from `data.metrics`; data values are shown in sentence case ("ACTIVE" -> "Active").
- **Interactions:** period toggle (`aria-pressed`); sortable tables; chart data-table toggles; heatmap cells by keyboard.
- **States:** each section has its own skeleton, empty and error (Retry).
- **Caveats:** both responses' `meta.caveats` are merged into the one Data notes panel. Partial cohort cells are hatched and marked "(partial)" in the data table (page-owned overlay on `Charts.heatmap`; the heatmap host uses `contain: inline-size` so it scrolls instead of widening the page).
- **Screenshot:** `var/screenshots/redesign-customers-1280.png`, `redesign-customers-390.png`.
