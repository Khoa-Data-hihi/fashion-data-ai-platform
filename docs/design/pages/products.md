# Products page (v0.2)

- **Who / question:** merchandisers. "How concentrated are sales, how do articles age, what sells, and where is an article like this?"
- **Headline rule:** the latest non-partial month of `/api/products/concentration` and the complete month with the highest concentration: "In 2020-08, the latest complete month, the top 1% of articles made 12.6% of sales across 1,534 articles sold; the most concentrated month was 2018-12 at 18.6%."
- **Layout:** 4 tiles (top 1% concentration and articles sold for the latest complete month, each "vs" the previous complete month; most concentrated month; best seller of the latest complete week from `/api/products/top`) > `.grid-main`: concentration line (proof) + articles-sold line in the side column > lifecycle chart (takeaway = strongest index group in the launch week) with "How the lifecycle curve is built" in details > top articles (period filter + sortable table) > find an article (search, filters, similar) > footnote.
- **Numbers:** `/api/products/{concentration,lifecycle,top,filters,search,similar/{id}}`.
- **States:** per-section skeleton, empty and error; tiles are placeholders replaced in place; search says the first query can take up to a minute (90 s timeout).
- **Caveats:** concentration, lifecycle and top-list `meta.caveats` are merged into the Data notes panel; the search note ("reads names and descriptions, not images") sits under the results. Article ids are text. No images.
- **Screenshot:** `var/screenshots/redesign-products-1280.png`, `redesign-products-390.png`.
