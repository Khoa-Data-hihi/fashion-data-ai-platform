# Portal redesign plan (v0.2)

Scope: the shell, the design tokens, the shared `UI.*` components and the Overview page as the reference.
Other pages inherit the look and are adapted one by one with the checklist in
[ui-guidelines.md section 12](ui-guidelines.md#12-how-to-adapt-a-page).

## 1. Subject, audience, job
- **Subject:** the weekly analytics desk of a fashion retailer: sales, customers, the product range and
  recommendations, on the H&M sample data (prices are a price index, never a currency).
- **Audience:** merchandisers, CRM and e-commerce leads who open it a few minutes a week, and analysts who drill down.
- **Primary job:** say in one sentence what changed last week, prove it with one chart, and point to the next action.

## 2. Palette (shell; charts keep the validated `dataviz` palette)
| Name | Hex | Role |
|---|---|---|
| Indigo denim | `#1e2b4a` | Sidebar background, brand mark. The one bold surface. |
| Denim ink | `#18233b` | Body text and headings (a deep indigo, not a tinted near-black). 15.6:1 on white. |
| Rinse blue | `#2e4c9a` | Links, buttons, the active state on light surfaces. 8.0:1 on white. |
| Topstitch ochre | `#d9a441` on denim, `#b8862b` on light | The stitch line: active nav item and the headline rule. Decorative only, never text, never a state. |
| Chalk | `#f0f2f5` | Page background (cool, not cream). |
| White | `#ffffff` | Cards, tables, charts (the chart palette was validated on this surface). |

Semantic colours (good, bad, warning, info) and the chart tokens (`--series-*`, `--seq-*`, `--div-*`) are unchanged:
they are the `dataviz` skill's validated light-mode palette, so the categorical check, the label-ink rule and the
contrast table in the guidelines still hold. Ochre is never used for warnings; warnings stay amber text on a tint
with a word ("Draft", "Caveat").

## 3. Typography
- **Data and interface:** a deliberate system stack led by Segoe UI Variable (Windows 11) and the Apple system face,
  `tabular-nums` for every number. No web font download, no CDN.
- **Editorial voice:** a system serif (`Iowan Old Style`, `Sitka`, `Charter`, `Cambria`, `Georgia`) only for the page
  title and the headline sentence. Two clearly different families: the serif speaks, the sans counts.
- Scale (1.25 ratio): 12 / 14 / 16 / 20 / 25 / 31 px; KPI values 28 px semibold, tabular. Line length of prose <= 72ch.

## 4. Layout
Shell, >= 1024 px:
```
+--------------+-----------------------------------------------------------+
| Fashion Data |  Overview (serif h1)                     Data as of 2020-09-22
| Platform     |  One-line purpose                        Synthetic sample  |
|              |  | Sales fell 6.6% in 2020-W38 ... (serif headline,        |
| Dashboard    |  |  ochre stitch rule on the left)                         |
| > Overview   |  > Data notes for this page (2)        (collapsed)          |
|   Trends     |  [filters]                                                 |
|   Customers  |  +----------+----------+----------+----------+             |
|   Products   |  | KPI      | KPI      | KPI      | KPI      |  one strip  |
|              |  +----------+----------+----------+----------+             |
| Ask & actions|  +-------------------------------+ +------------+          |
|   ...        |  | proof chart (2/3)             | | side (1/3) |          |
| Data         |  +-------------------------------+ +------------+          |
| architecture |  > details (collapsed)                                     |
|   ...        |  footnote                                                  |
+--------------+-----------------------------------------------------------+
```
640-1023 px: the sidebar is hidden behind a "Menu" button in a slim top bar and opens over the page.
Under 640 px: the top bar shows a native `<select>` grouped by the same three groups (no menu button).
Content is left aligned; the content column caps at 1200 px.

Standard page:
```
[h1 title]                                   [data as of, dataset]
[purpose, one line]
| headline sentence from the API numbers
> Data notes (collapsed)
[filter bar]
[KPI strip: <= 4 tiles, change + comparison + sparkline]
[proof chart 2/3][side card 1/3: second-row metric, alerts with one action]
> Details (collapsed): tables, method notes
footnote
```

## 5. Principles
1. One headline sentence per page, built from API values; the rest of the page proves it.
2. At most 4 KPI tiles in a row. Tiles sit in one joined strip, not four floating cards.
3. The proof chart comes straight after the KPIs. Tables and method notes are collapsed.
4. An alert ends with one concrete action (a link or button with a verb).
5. Status (data as of, synthetic sample) is said once, quietly, in the page header.
6. Tokens only, no inline styles, sentence case, plain words. No technical or tooling words on business pages.
7. Motion only answers an action (opening a panel, the menu). Reduced motion is respected.

## 6. What I changed after reviewing against generic defaults
The first plan was a light-grey page, a white sidebar with a blue pill for the active item, uppercase group
eyebrows, and five KPI cards with identical shadows: the SaaS-card kit. I changed four things. The sidebar became
the single bold surface (indigo denim), and the active item is marked with an ochre topstitch line instead of a
filled pill, which ties the shell to the subject (denim and its stitching) rather than to any dashboard template.
Group titles are sentence-case labels, not tracked capitals. KPI tiles are joined into one strip with hairline
dividers and no shadow, so the row reads as one comparison instead of a grid of cards. The status line was a
middle-dot meta string inside a coloured banner; it is now two quiet lines in the page header, and caveats moved into
a collapsed "Data notes" panel. I kept the warm serif out of the background (the page is cool chalk, not cream) and
kept monospace off data labels.
