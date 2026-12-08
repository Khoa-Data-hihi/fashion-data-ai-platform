# Platform (`#/platform`) (v0.2)

- **Who / question:** the data team: "Is the data platform healthy?"
- **Headline rule:** "All T data tests passed in the last build on DATE" (or "F of T failed") + ", and definitions cover X% of N columns with no gaps / with G gaps."
- **Layout:** tabs Health / Lineage / Data files / Tools. Health: 4 tiles (data tests, definition coverage, golden questions, query tools + search index); a warning banner only when something fails; cards for tests, definition coverage (progress bar), search index, golden questions.
- **Lineage:** SVG graph (sources, silver, gold, intermediate, marts), hover or focus highlights neighbours with a tooltip; legend by domain; the same data as a table in a collapsed panel.
- **Numbers and API source:** `GET /api/platform`. No caveats today (`meta.caveats` empty).
- **Words:** no mention of AI agents; tools are "the query tools behind the analysis workflows and the Question board".
- **States:** no lineage; no manifest; search index missing.
- **Screenshots:** `var/screenshots/redesign-platform-1280.png`, `-390.png`; lineage tab `platform-lineage-1280.png`.
