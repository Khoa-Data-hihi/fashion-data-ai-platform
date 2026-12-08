# UI guidelines v0.2

Applies to the portal (`apps/portal/static/`). Tokens: `css/tokens.css`. Components: `css/base.css`, shell and states `css/layout.css`, charts `css/charts.css`. Live showcases (open from disk or via the portal server): `design-system.html` (components) and `charts-demo.html` (every chart type, demo values). Shell, page contract and chart API: sections 9 to 11. **Adapting a page to v0.2: section 12.** Design rationale and palette: [redesign-plan.md](redesign-plan.md). Source: docs/design.md §12, §12.1, §13.4. Light mode only in v0.

## 1. Purpose and principles
1. **5-second comprehension.** One primary message per page, stated in the title or first KPI. Order: KPIs, main chart, detail table.
2. **Honest data.** Every page and every number shows its **period** and **"Data as of 2020-09-22"** (`data_through` from the API). Prices say **"price index"**, never a currency. Metrics not certified carry a **Draft metric** badge.
3. **No business maths in the browser.** Never sum breakdown rows or compute ratios in JS. `(All)` rows come from the API.
4. **Accessible by default.** Contrast, keyboard, text alternatives, no colour-only meaning.
5. **No one-off styles.** Use tokens and the classes below; add a token first if one is missing.

## 2. Layout and page anatomy
Shell: `.shell` grid with the `.sidebar` (indigo denim, 248px) on the left from 1024px; under 1024px a `.topbar` with a
**Menu** button (`#nav-toggle`, opens the sidebar as a drawer, Escape closes) and, under 640px, a grouped `<select id="page-pick">`
instead of the menu. Content `.page` (max 1200px, 32px side padding on desktop, 24px vertical rhythm). Order, top to bottom:

1. `.page-header` (built by the shell): serif `.page-title` (h1), `.page-purpose` (one line), `.page-headline` (the headline
   sentence, filled by `ctx.setHeadline`), and on the right the quiet status `.asof` ("Data as of 2020-09-22" / "Synthetic sample").
   This is the only place the status is said.
2. `#data-banner`: draft badge and the collapsed **Data notes** panel (`meta.caveats`), built by the shell from `ctx.setMeta`.
3. `.filter-bar`: period first, then dimension filters (`.filter-bar__field`, `.filter-bar__label`), buttons `.btn`, `.btn--secondary`.
4. `.kpi-row`: 2 to 4 `.kpi-tile` (they join into one strip). A 5th metric goes to a side card or a second compact row.
5. The proof chart in `.chart-card` (with a `takeaway` line); side column in `.grid-main` > `.side-stack`; secondary charts in `.grid-2` / `.grid-3`.
6. Details collapsed in `UI.details(...)`: tables, method notes, long explanations.
7. `.page-footnote`: period, `data_through`, price-index note, source metric ids.

Helpers: `.sr-only`, `.skip-link` (first element of body, targets `#main`).

## 3. Design tokens (`tokens.css`)
**Surfaces and ink:** `--color-page #f0f2f5` (chalk), `--color-surface #ffffff`, `--color-surface-alt #eaedf2`, `--color-border #d3d8e0`, `--color-grid #e7e7e7`, `--color-axis #8a8f98`, `--color-text #18233b` (denim ink), `--color-text-muted #4f5a70`, `--color-accent #2e4c9a` (rinse blue), `--color-accent-hover #233a78`, `--color-focus #0e3d7e`.

**Shell:** `--color-nav-bg #1e2b4a` (indigo denim), `--color-nav-hover #273760`, `--color-nav-active #2c3b61`, `--color-nav-text #dce2ee` (10.8:1), `--color-nav-strong #ffffff`, `--color-nav-muted #a9b4c9` (6.7:1, group titles), `--color-stitch #d9a441` (topstitch line on denim), `--color-stitch-light #b8862b` (headline rule on light). The stitch colours are decorative lines only: never text, never a state.

**Semantic (text-safe, with tinted background):** good `#006c10` / `#e3f4e6`; bad `#b3201f` / `#fbe6e6`; neutral `#565b64` / `#eef0f3`; warning `#7a4b00` / `#fff1cf`; info `#0f4a96` / `#e3eefb`. Always pair with an icon or word (▲ ▼ ▬, "Draft").

**Categorical (8, fixed order, never cycled; marks only, never text):**
`--series-1 #257de0` blue, `-2 #f47230` orange, `-3 #00b894` aqua, `-4 #f2a600` yellow, `-5 #ee7fac` magenta, `-6 #008a17` green, `-7 #6a4ce2` violet, `-8 #ec4647` red; `--series-other #8a8f98` for "Other". A 9th series is folded into Other or split into small multiples. Colour follows the entity, not its rank. Palette taken from the `dataviz` skill's validated reference (light mode).

**Sequential (one hue, light to dark, magnitude):** `--seq-1 #cce3fd`, `-2 #9dc8f7`, `-3 #6aabf1`, `-4 #338ced`, `-5 #1b64be`, `-6 #0e3d7e`.
**Diverging (polarity, neutral midpoint):** `--div-neg-3 #b8470d`, `-2 #f47230`, `-1 #f9b48f`, `--div-mid #efefef`, `--div-pos-1 #9dc8f7`, `-2 #338ced`, `-3 #0f4a96`. Midpoint is always grey.

**Spacing (4px base):** `--space-1..7` = 4, 8, 12, 16, 24, 32, 48.
**Type:** `--font-sans` (Segoe UI Variable / Apple system stack) for data and interface; `--font-serif` (Iowan Old Style, Sitka, Charter, Cambria, Georgia) only for the page title, the headline sentence and the brand. No web fonts. `--text-xs .75rem`, `-sm .875rem`, `-md 1rem`, `-lg 1.25rem`, `-xl 1.5625rem`, `-2xl 1.9375rem`, `-kpi 1.75rem`; `--measure 72ch` for prose; line height 1.5 (1.2 for headings and KPI). Numbers use `font-variant-numeric: tabular-nums`.
**Radius:** `--radius-sm 4px`, `-md 6px` (controls), `-lg 10px` (cards, strips), `-pill 999px`. **Shadow:** `--shadow-1` (cards), `--shadow-2` (popovers, tooltips). **Focus:** `--focus-ring` (2px white gap + 2px `--color-focus`).

### Contrast results (WCAG 2.x, computed from tokens.css; all text pairs >= 4.5:1)
| Text on background | Ratio |
|---|---|
| text / surface, page | 15.64, 13.95 |
| text-muted / surface, page, surface-alt | 6.93, 6.18, 5.75 |
| accent / surface, page, info-bg | 8.03, 7.16, 6.84 |
| nav-text, nav-muted, nav-strong / nav-bg | 10.77, 6.71, 14.0 |
| text-on-accent / accent | 8.03 |
| good / surface, good-bg | 6.66, 5.82 |
| bad / surface, bad-bg | 6.68, 5.59 |
| neutral / surface, surface-alt | 6.83, 5.98 |
| warning / surface, warning-bg | 7.41, 6.61 |
| info / surface, info-bg | 8.61, 7.33 |
| focus ring / surface | 10.57 (needs 3:1) |

Non-text marks on white: axis 3.25, series-1 4.13, -6 4.52, -7 5.61, -8 3.79, other 3.25 (all >= 3:1). Series 2, 3, 4, 5 are 2.05 to 2.88 (decorative fills; allowed only with a legend plus direct labels or a table view, per the dataviz skill; never use them for thin text or lone lines without a label). Decorative card borders (1.61) are not relied on for meaning; form controls use `--color-axis`.

## 4. Components and class names
| Component | Classes |
|---|---|
| KPI tile | `.kpi-tile` (+ `--compact` for a side card or second row), `.kpi-tile__label`, `.kpi-tile__value`, `.kpi-tile__unit`, `.kpi-tile__delta` + `--good`/`--bad`/`--neutral`, `.kpi-tile__period`; container `.kpi-row` |
| Chart card | `.chart-card`, `.chart-card__head`, `.chart-card__title`, `.chart-card__takeaway` (the one sentence it proves), `.chart-card__sub` (unit, period), `.chart-card__actions`, `.chart-card__body`, `.chart-card__note` (text alternative, caveats); legend `.chart-legend`, `.chart-legend__item`, `.chart-legend__swatch` (+ `--2`, `--3`) |
| Table | `.table-wrap`, `.data-table`, numeric cells `.num`; always `<caption>` and `<th scope>` |
| Filter bar | `.filter-bar`, `.filter-bar__field`, `.filter-bar__label`, `.btn`, `.btn--secondary` |
| Banner | `.banner` + `--info`/`--warning`/`--error`, `.banner__title` |
| Badge | `.badge` + `--draft`/`--reviewed`/`--published` (text always visible) |
| States | `.state` (empty), `.state--error`, `.state__title`, `.skeleton` (loading); error has a Retry `.btn` |
| Shell nav | `.sidebar`, `.sidebar__brand`, `#tab-nav` > `.nav-group` > `.nav-group__title` + `.nav-list` > `.nav-link` (`aria-current="page"`, dashed stitch line); `.topbar`, `.topbar__menu`, `#page-pick` |
| Status | `.asof` > `.asof__date`, `.asof__dataset` (page header, built by the shell) |
| Data notes | `.data-banner` with `UI.caveatPanel(caveats)`: `<details class="details details--notes">`, list `.caveat-list` > `.caveat` (+ `.chip__code`) |
| Headline | `.page-headline` (serif, stitch rule); filled with `ctx.setHeadline(text)`; `UI.headline(text)` inside a body |
| Collapsible | `UI.details({summary, open, className}, ...children)`: `.details`, `.details__summary`, `.details__body` |
| Action | `UI.action({href, text})` -> `a.btn.btn--secondary.action` (one verb, e.g. "Review open alerts") |
| Page grid | `.grid-main` (2/3 + 1/3 from 1024px), `.side-stack`, `.prose`; alert summary `.alert-summary`, `__list`, `__item`, `__sev--warning/--bad` |
| Caveat chip | `.chip`, `.chip__code` (code then plain words, no separator); text always visible |
| In-page tabs | `.tabs`, `.tabs__list`, `.tabs__tab` (`aria-selected`), `.tabs__panel`; `UI.tabs()` implements the WAI-ARIA tab pattern |
| Sortable table | `.data-table__sort` (a real `<button>` inside `<th aria-sort>`), built by `UI.table()` |
| Toast, copy id | `.toast-region`, `.toast`; `.copy-id` (shortened id plus Copy button) |
| Chart internals | `.chart`, `.chart__scroll`, `.chart__tooltip`, `.chart__toggle`, `.chart__table`, `.chart__notes` (see section 10) |
| Report card (Review desk) | `.report-card`, `.report-card__title`, `.report-card__meta` (status badge, skill, `data_through`, reviewer), `.report-card__checks` (pre-check results), `.report-card__actions` |
| Layout | `.page`, `.page-header`, `.page-title`, `.page-purpose`, `.asof`, `.grid-2`, `.grid-3`, `.page-footnote`, `.shell` |

Rules: KPI tile shows label, value, unit, delta vs the comparison period (state which), period. Delta colour means good or bad for the business, plus arrow and sign. Loading shows `.skeleton` with `role="status"`; empty says what filter caused it; error says what failed and offers Retry. Ask AI tab is rendered only when the backend reports it configured.

## 5. Chart rules
| Question | Chart |
|---|---|
| How does it change over time? | Line (area only for one series) |
| Which is bigger? | Horizontal or vertical bar, sorted, zero baseline |
| What is it made of? | Stacked bar of up to 5 parts (normalised for shares); pie/donut only for 2 to 5 slices |
| How is it spread? | Histogram (fixed, labelled bins) |
| How does retention or a pattern vary across cohort x period? | Heatmap on the sequential scale, values in cells or tooltip |
| Where do we lose people? | Funnel as horizontal bars with step conversion; for H&M it is the purchase journey (1st to 2nd to 3rd purchase), not web events |
| Two measures, different scale? | Two charts or small multiples. **Never dual axes.** |

Axes and labels:
- Bars start at zero; lines may crop but say so. One axis per chart. Units in the subtitle or axis title ("price index", "%", "customers").
- Direct-label lines at their ends; keep a legend for 2+ series; label selectively, not every point.
- Time on x, ISO weeks (Monday start) labelled "2020-W33". COVID period shaded with a label, not colour alone.
- Always show the comparison period when showing a change. Recessive grid (`--color-grid`), axis `--color-axis`; text in text tokens, never series colours.
- Marks: 2px lines, 8px+ markers, 2px surface gap between stacked segments.
- Tooltip (on hover and keyboard focus): entity name, period, value with unit, comparison value or delta, and "data as of 2020-09-22" in the footnote, not repeated per tooltip. Never the only place a value exists: provide a table view.
- Heatmap/diverging scales: midpoint grey; sequential for magnitude only.

## 6. Accessibility checklist
- [ ] Text contrast >= 4.5:1, graphics and focus ring >= 3:1 (see table above).
- [ ] Everything reachable and operable by keyboard; logical tab order; skip link works.
- [ ] Visible focus ring (`:focus-visible` uses `--focus-ring`); never `outline: none` without a replacement.
- [ ] Landmarks: `header`, `nav aria-label`, `main#main`; one `h1`; headings in order.
- [ ] Each chart: `role="img"` + `aria-label` on the SVG, and a text alternative (`.chart-card__note` or a table) stating the main finding.
- [ ] No colour-only meaning: deltas have arrows and signs, statuses have words, series have legend or direct labels.
- [ ] Loading uses `role="status"`; errors use `role="alert"`.
- [ ] Respect `prefers-reduced-motion`. Touch targets >= 40px high.
- [ ] Page zooms to 200% without horizontal scroll (tables scroll inside `.table-wrap`).

## 7. Responsive breakpoints
Breakpoints 640 and 1024 only. `< 640px`: page select in the top bar, one column, KPI tiles stacked. `640-1023px`: Menu button opens the sidebar drawer. `>= 640px`: `.kpi-row` 2 columns, `.grid-2` 2 columns. `>= 1024px`: sidebar visible, `.kpi-row` 4 columns, `.grid-main` 2/3 + 1/3, `.grid-3` 3 columns. Container caps at 1200px. Charts use `viewBox` and scale to width; wide tables scroll inside `.table-wrap`.

## 8. Page-brief template
```
Page / tab:
Who uses it and the one question it answers:
Primary message (one sentence):
Metric ids shown (semantic layer; no new formulas):
Period options and default / comparison period:
Filters and drill-down target:
Charts (question -> chart type, unit):
Detail table columns:
API endpoint(s), params, response keys (data, period, data_through, status):
Draft metrics on the page (badge):
States: empty / loading / error text:
Footnote text (period, data_through, price index):
Accessibility notes (text alternatives):
Screenshot path: var/screenshots/<page>.png
```

## 9. Shell and page authoring (stage 1 of the front end)
Files (all plain scripts, no build step, work from any static server): `index.html`, `js/state.js`, `js/api.js`, `js/ui.js`, `js/charts.js`, `js/pages/<slug>.js` (one per tab), `js/app.js`. Global objects: `State`, `Api`, `UI`, `Charts`, `Pages`.

**Navigation groups (fixed order, `GROUPS` in `js/app.js`):** *Dashboard*: Overview `overview`, Trends `trends`, Customers `customers`, Products `products`. *Ask & actions*: Recommendations `recommendations`, Question board `question-board`, Review desk `review-desk`, Alerts `alerts`, Ask AI `ask-ai`. *Data architecture*: Semantic catalog `semantic-catalog`, Platform `platform`. Routes are hash routes: `#/overview`, `#/trends?period=last_13_weeks&dimension=sales_channel`. **Ask AI** is added to the nav (and the select) only if `GET /api/status` returns `data.ask_ai.configured === true`.

**How to add or fill a page**
1. Edit `js/pages/<slug>.js` (the stub renders "Page coming next"). Register: `window.Pages['<slug>'] = { title, purpose, filters, load(ctx, el) }`.
   - `title` (becomes the h1 and `document.title`), `purpose` (one line), `filters`: `['period','dimension']` (default), a subset, or `[]`/`false` to hide the bar.
   - `load(ctx, el)`: render into `el` (an empty div you own). Return a Promise if you fetch; the shell shows a skeleton until it settles and shows the error state with Retry if it rejects. `load` runs again whenever a global filter changes.
   - `ctx`: `Api`, `State`, `UI`, `Charts`, `filters` (`{period, dimension}`), `params` (route query), `route`, `isCurrent()` (false once the user navigated away: check before drawing late results), `setMeta(meta)` (pass the API `meta` unchanged: the header status shows `data_through` and the dataset, the data-notes panel lists `meta.caveats`, the draft badge follows `meta.status`), `setHeadline(text)` (the headline sentence under the title).
2. A new tab is a one-line change in a group of `GROUPS` in `js/app.js` plus a `<script>` line in `index.html`. Keep the order of section 9 unless docs/design.md §12 changes.
3. Page skeleton:
```js
load: function (ctx, el) {
  var UI = ctx.UI, f = ctx.filters;
  return ctx.Api.get('/api/kpis/overview', { period: f.period, dimension: f.dimension }).then(function (r) {
    if (!ctx.isCurrent()) return;
    ctx.setMeta(r.meta);                                   // banner + "Data as of"
    var card = UI.chartCard({ title: 'Sales by week', sub: 'price index, last 4 weeks' });
    UI.replace(el,
      UI.h('div', { class: 'kpi-row' }, r.data.kpis.map(function (k) {
        return UI.kpiTile({ label: k.label, value: UI.fmt.number(k.value), unit: k.unit, delta: UI.fmt.delta(k.delta, { kind: 'percent' }),
          compare: 'vs previous 4 weeks', period: r.meta.period, status: k.status, spark: { values: k.trend, format: 'index' } });
      })),
      card.card, UI.footnote({ period: r.meta.period, dataThrough: r.meta.data_through, priceIndex: true, sources: ['sales_index'] }));
    ctx.Charts.line(card.body, r.data.series, { x: r.data.weeks, format: 'index', yLabel: 'Sales (price index)' });
  });
}
```

**`js/api.js`.** `Api.get(path, params, {fresh, timeout})` and `Api.post(path, body)` resolve to `{data, meta}` (the `{data, meta}` envelope is unwrapped; a bare JSON body becomes `data`). An error envelope `{error:{code,message,hint}}`, a non-2xx status, a timeout (15 s) or a network failure rejects with an `ApiError` (`code`, `message`, `hint`, `status`); render it with `UI.error(err, retryFn)`. GET answers are cached in memory for 60 s (`fresh: true` bypasses, `Api.clearCache()`). `window.FDP_API_BASE` sets a base URL.
**Mock mode:** open any page with `?mock=1` (e.g. `index.html?mock=1#/trends`). Requests read `static/mock/<path without /api/>.json`, e.g. `/api/status` reads `mock/status.json`, `/api/kpis/overview?period=x` reads `mock/kpis/overview.json` (query ignored). Fixtures use the same envelope as the API: `{"data": ..., "meta": {"data_through": "2020-09-22", "dataset_label": "synthetic sample", "caveats": [{"rule": "BR05", "text": "channel mapping assumed"}]}}`. Fixtures hold synthetic numbers only.

**`js/state.js`.** `State.get()` returns `{period, dimension}`; `State.set(patch)`; `State.subscribe(fn)`; `State.options()` / `State.setOptions({periods, dimensions})` replace the placeholder option lists once the API serves them. The shell mirrors the filters into the hash (`#/trends?period=...`) so a view can be shared.

**`js/ui.js` helpers** (text is always inserted as text, never HTML):
| Need | Call |
|---|---|
| Element | `UI.h('div', {class:'x', text:'hi', onclick:fn}, child, [children])`, `UI.replace(el, ...nodes)` |
| Numbers | `UI.fmt.number(v, dp)`, `.compact(v)`, `.percent(ratio, {dp, points})`, `.priceIndex(v, {dp, unit})` ("0.032 price index"), `.delta(v, {kind:'percent'\|'points'\|'number', goodWhen:'up'\|'down'\|'none'})` returns `{text, tone}` with arrow and sign, `.week('2020-W33')`; missing values show an em dash. en-US separators always. |
| States | `UI.skeleton(n)`, `UI.empty(title, message)`, `UI.error(err, onRetry)` |
| Banners, notes | `UI.banner({tone, title, text})`, `UI.dataBanner(meta)` (null when nothing applies), `UI.caveatPanel(caveats, {title, open})`, `UI.details({summary, open}, ...nodes)`, `UI.footnote({period, dataThrough, priceIndex, sources, text})` |
| Badges | `UI.draftBadge()`, `UI.statusBadge('draft'\|'reviewed'\|'published')` (certified shows none), `UI.caveatChip('BR05', 'channel mapping assumed')` |
| Page parts | `UI.pageHeader({title, purpose, headline, badges, meta})`, `UI.headline(text)`, `UI.action({href, text})`, `UI.filterBar({fields, values, onChange, actions})`, `UI.kpiTile({label, value, unit, delta, compare, period, status, caveats, spark, compact})`, `UI.chartCard({title, takeaway, sub, note, actions})` returns `{card, body}` |
| Table | `UI.table({caption, columns:[{key,label,num,sortable,format,render,sortValue}], rows, sort})`; header buttons set `aria-sort`; `wrapper.setRows(rows)` |
| Tabs | `UI.tabs({label, tabs:[{id,label,render(panel)}]})` (arrow keys, Home, End; panels render lazily) |
| Misc | `UI.toast(msg)`, `UI.copy(text)`, `UI.copyId(id)` (shows `UI.shortId`, copies the full id), `UI.uid(prefix)` |

Rules for page code: never sum, average or divide API numbers; format them only. Draft metrics get `UI.draftBadge()` (or `status:'draft'` on the KPI tile). Filters that apply must be named in the subtitle or footnote.

## 10. Chart library (`js/charts.js`, `css/charts.css`)
Dependency-free SVG. Every call replaces the chart in the host element (`Charts.line(el, ...)` twice redraws). Every chart is responsive (the SVG `viewBox` equals the real width, redrawn by a `ResizeObserver`, so text keeps its size; wide heatmaps scroll inside a focusable region), has `role="img"` and an `aria-label` that states the finding (range, first and last values, top items), keyboard-focusable marks with tooltips (arrow keys, Home, End, Escape), and a **Show data table** button that reveals a real `<table>` of the same values (caption, `th scope`). Colours come from tokens only; labels use text tokens. Numbers are never computed by the library (the waterfall draws the totals it is given; only layout uses running positions).

| Call | Data | Options |
|---|---|---|
| `Charts.line(el, series, opts)` | `series = [{name, values:[n\|null], color?}]` | `x` (category labels, required), `format`, `yLabel`, `xLabel`, `title`, `label`, `baseline` (`'auto'` default, `'zero'`, `'data'`), `area` (single series only), `height`, `directLabels` (default true), `bands:[{from,to,label}]` (shaded period such as COVID), `markers:[{x,label}]` (numbered user annotations, listed under the chart), `tableOpen` |
| `Charts.bar(el, items, opts)` | `[{label, value, color?}]` | `orientation` (`'horizontal'` default, `'vertical'`), `sort` (`'desc'` default, `'asc'`, `'abs'`, `false`), `format`, `unit`, `signed`, `valueLabels`, `title`, `categoryLabel`, `tableOpen` |
| `Charts.stacked(el, data, opts)` | `{categories:[..], series:[{name, values:[..]}]}` | `orientation`, `normalize` (draws each bar to 100 percent; the table keeps raw values), `format`, `unit`, `categoryLabel` |
| `Charts.heatmap(el, matrix, opts)` | `matrix[row][col]`, `null` = no data | `rows`, `cols`, `rowTitle`, `colTitle`, `format`, `scale` (`'sequential'` default, `'diverging'` with a grey midpoint at 0), `min`, `max` |
| `Charts.sparkline(el, values, opts)` | `[n..]` | `label`, `format`, `width`, `height`, `color` (no table toggle: for KPI tiles; the aria-label gives first, last, low, high) |
| `Charts.waterfall(el, data, opts)` | `{start:{label,value}, steps:[{label,value}], end:{label,value}}` | `format`, `unit`, `baseline` (`'zero'` default; use `'data'` when steps are small next to the totals: the chart then says the axis is cropped) |
| `Charts.contribution(el, items, opts)` | signed `[{label, value}]` | as `bar`; horizontal, sorted by size, blue for increases and orange for decreases plus an explicit +/- sign |
| `Charts.scatter(el, points, opts)` | `[{x, y, label, group?}]` | `xLabel`, `yLabel` (always set them), `xFormat`, `yFormat`, `groups`, `height` |

`format` is a key (`int`, `dec1`, `dec2`, `dec3`, `dec4`, `index` (price index, 3 decimals), `percent` (value is a ratio), `percent_points`, `compact`) or a function. Axis ticks switch to compact above 10,000 and gain decimals when they would repeat.

Behaviour rules built in (follow them when extending):
- **Baseline.** Bars, stacked bars and waterfalls start at zero unless the waterfall is told `baseline:'data'`. Lines choose automatically (`'auto'`): zero unless every value sits above 60 percent of the maximum; a cropped axis always prints "Vertical axis does not start at zero."
- **Series limits.** Colours are assigned in fixed order from `--series-1..8`; a ninth series gets `--series-other`. More than 5 series (or scatter groups) opens the data table by default and relies on direct labels plus the legend. A legend appears for 2 or more series; a single series has none (the title names it).
- **Direct labels.** Line ends are labelled "Name value" unless the width is under 520px or labels would touch (then the legend and tooltip carry the identity, and a note says so).
- **Marks.** 2px lines, 8px+ end dots with a 2px surface ring, bars at most 24px thick with a 4px rounded data end, 2px surface gaps between stacked segments, 24px hit area on scatter points.
- **Labels inside marks** use dark or white ink chosen at run time so the pair meets 4.5:1; where neither does (series 1 and 8) the value sits on a small surface-coloured pill. A label that does not fit is skipped (value stays in tooltip and table).
- **Heatmap** uses the 6-step sequential scale (7-step diverging with a grey midpoint) with a legend of value ranges, values in cells when a cell is at least 38px wide.
- **Keyboard.** Line: the plot is one tab stop, left/right arrows move between periods. Bars, cells, points: one tab stop, arrows move (up/down also move rows in a heatmap). Focus shows a 3px ring and the same tooltip as hover; the live region announces the value.

## 11. Tests
`uv run pytest tests/ui -q` (marker `ui`). `tests/ui/conftest.py` serves `apps/portal/static` with a stdlib static server and drives Chromium via Playwright (`uv sync --extra ui` then `uv run playwright install chromium`; without the browser the tests skip with that instruction). `test_shell.py` covers the three nav groups and their order, Ask AI hidden/shown, the select under 640px, the menu drawer at 800px, skip link, keyboard (Tab and arrows), the status line and the collapsed data notes, and saves `redesign-*.png`; `test_charts.py` every chart in `charts-demo.html`; `test_a11y_static.py` (no browser) checks token contrast for every text pair in the CSS, focus styles, no hard-coded colours, text alternatives. Screenshots go to `var/screenshots/<name>.png`. Page authors add `tests/ui/test_<page>.py` that opens `index.html?mock=1#/<slug>` with the `portal` fixture and calls `portal.assert_clean()` and `portal.screenshot('<slug>')`.

## 12. How to adapt a page
Pages inherit the shell, tokens and components automatically; this list turns an inherited page into a v0.2 page.
`js/pages/overview.js` is the reference.
1. **Headline.** After the fetch, call `ctx.setHeadline('...')` with one sentence built from API values (pick the largest
   change or the top item; never compute a new number). Drop "How to read this page" paragraphs from the top.
2. **KPIs.** At most 4 tiles in `.kpi-row`. Extra metrics go to a `.side-stack` as `compact: true` tiles or to a second
   `.kpi-row`. Every tile: value, delta with arrow and sign, comparison ("vs 78.1 in 2020-W37"), period.
3. **Proof chart.** Right after the KPIs, in `UI.chartCard({title, takeaway, sub})`; `takeaway` says what the chart shows.
   Use `.grid-main` when one side card belongs next to it.
4. **Collapse the rest.** Long tables, reading guides and method text go in `UI.details({summary: 'Plain words'}, ...)`.
5. **Caveats.** Pass `r.meta` to `ctx.setMeta` unchanged; the shell shows them in the collapsed Data notes panel. Delete
   local caveat boxes (`.pa-caveats`, "Caveats from the API") and local chip mapping by BR code (the API caveats are
   now plain sentences without codes). A caveat about one tile goes on that tile (`caveats: [{text}]`).
6. **Status once.** Do not print "Data as of" or "synthetic sample" in the body except in `UI.footnote`.
7. **Alerts and next steps** end with one `UI.action({href, text})` whose text is a verb ("Review open alerts").
8. **Words.** Sentence case, plain words, no tooling names (no "agent", "Claude", "LLM", "API", "mart", "dbt") on
   business pages; the Review desk says "reports produced by the analysis workflows". No middle-dot meta strings,
   no ALL CAPS labels, no inline `style=`.
9. **Check.** `uv run pytest tests/ui -q`, then look at the 1280 and 390 screenshots.
