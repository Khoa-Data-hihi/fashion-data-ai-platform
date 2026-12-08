# Trends page (v0.2)

- **Who / question:** analysts. "How has one certified metric moved over time, overall or split by one dimension?"
- **Headline rule:** from the API `summary`. No split: "<metric> peaked at <max> in <period> and its lowest was <min> in <period>." With a split: the series with the highest `max` is named ("Split by sales channel, Store reached the highest ..."). When the minimum falls in a partial period the low is not quoted; the sentence says that period is still partial.
- **Layout:** filter form (area, metric, grain, split, from, to) > 4 tiles for the headline series (highest, lowest, latest, largest change between two periods, partial periods marked) > proof line chart with takeaway, partial-period note and, for channel splits or channel metrics, the API's channel sentence as an inline note > "Summary per series" in a details panel (open when there are 2+ series) > footnote.
- **Numbers:** `GET /api/metrics` (certified metrics, grains, dimensions); `GET /api/trends` (`series`, `summary`, `annotations`, `meta.caveats`). Labels come from `metric_info.label`; no ids are shown.
- **Interactions:** all filters synced to the hash (`#/trends?domain=&metric=&grain=&dim=&start=&end=`); impossible combinations disabled; an impossible link is adjusted and says so; chart data-table toggle.
- **States:** skeleton; empty range; start after end; API refusal inline (message, hint, Retry) with the filters still usable.
- **Caveats:** `meta.caveats` of the trend response go to the collapsed Data notes panel (the catalogue's own notes are not shown).
- **Screenshot:** `var/screenshots/redesign-trends-1280.png`, `redesign-trends-390.png`.
