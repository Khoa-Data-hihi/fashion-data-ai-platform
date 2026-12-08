# Recommendations page (v0.2)

- **Who / question:** whoever judges the recommenders. "Do they beat popularity offline, and what would one customer see?"
- **Headline rule:** the overall model row with the highest `map_at_12`, plus the served blend: "Age-band popularity had the highest MAP@12 in the test week (0.0284, 1.23x the popularity baseline); the blend that customers are shown scored 0.0247 (1.07x)."
- **Layout:** 4 tiles (blend MAP@12 with lift and the popularity value, plus an "offline, one past week" note; highest MAP@12; segments where the blend trails popularity with the alert state; customers evaluated) > breakdown filter > `.grid-main`: lift bars (proof, baseline at 1.00x, "measured offline" note) + side column with the trust note (the API `caveat`, in plain words) and the quality alert ending in one action to the Alerts page > "Model quality table" and "What the measures and models mean" in details > one-customer section (picker, profile with "channel mapping assumed, not confirmed" on preferred channel, 12 recommendations with reasons; badge legend in details).
- **Numbers:** `/api/reco/overview`, `/api/reco/customers`, `/api/reco/customer/{prefix}`. Metric labels from `data.metrics`; segment values in sentence case ("active_light" -> "Active light").
- **Interactions:** breakdown and segment selectors; sortable table; customer picker (`#/recommendations?customer=<8 chars>`).
- **States:** per-section skeleton, empty and error (Retry).
- **Caveats:** overview and customer `meta.caveats` merged into the Data notes panel. Full customer ids never reach the browser. Lift bars are HTML bars; their values are also in the table.
- **Screenshot:** `var/screenshots/redesign-recommendations-1280.png`, `redesign-recommendations-390.png`.
