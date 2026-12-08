"""Overview, Trends, Customers, Products and Recommendations on the REAL app (sample warehouse, read-only)."""
from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.ui

HEX64 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
SEARCH_TIMEOUT = 120_000  # the first query loads the local embedding model

# page -> selector that exists only once its data has rendered
READY = {
    "overview": ".kpi-tile",
    "trends": ".chart-card svg[role=img]",
    "customers": "[data-cohort] svg[role=img]",
    "products": "#top-out table",
    "recommendations": "li[data-rank]",
}


def open_page(portal, slug: str, query: str = "") -> None:
    portal.goto("", hash_=f"#/{slug}{query}", mock=False)
    portal.page.wait_for_selector(READY[slug], timeout=30_000)
    portal.page.wait_for_load_state("networkidle")


def tab_to(page, css: str, limit: int = 250) -> None:
    """Press Tab until the focused element matches ``css`` (keyboard reachability)."""
    for _ in range(limit):
        page.keyboard.press("Tab")
        if page.evaluate("s => !!document.activeElement && document.activeElement.matches(s)", css):
            return
    raise AssertionError(f"not reachable with Tab: {css}")


@pytest.mark.parametrize("slug", list(READY))
def test_loads_clean_without_full_customer_ids(live, slug):
    responses = []
    live.page.on("response", lambda r: responses.append(r))
    open_page(live, slug)
    live.assert_clean()
    assert live.page.locator("#page-body svg[role=img][aria-label], #page-body [role=img][aria-label]").count() >= 1
    assert not HEX64.search(live.page.content())
    api = [r for r in responses if "/api/" in r.url]
    assert api, "the page made no API call"
    for response in api:
        assert not HEX64.search(response.url)
        assert not HEX64.search(response.text()), f"full id in {response.url}"
    assert "synthetic" in live.page.locator("#page-header .asof").inner_text().lower()
    live.screenshot(f"{slug}-1280")


@pytest.mark.parametrize("slug", list(READY))
def test_no_horizontal_scroll_at_390px(live_mobile, slug):
    open_page(live_mobile, slug)
    live_mobile.assert_clean()
    live_mobile.screenshot(f"{slug}-390")
    width, inner = live_mobile.page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert width <= inner, f"{slug}: {width} > {inner}"


PAGES_A = ["trends", "customers", "products", "recommendations"]
SNAKE_IDS = re.compile(r"\b(?:map_at_12|recall_at_12|lift_vs_popularity_map|customers_evaluated|repurchase_share|online_share|"
                       r"active_customers|repeat_rate|new_share|omnichannel_share|top1pct_concentration|articles_sold|"
                       r"new_customers_unreported|sales_channel|preferred_channel|age_band|active_light|active_frequent)\b")


@pytest.mark.parametrize("slug", PAGES_A)
def test_v02_structure_and_plain_words(live, slug):
    open_page(live, slug)
    page = live.page
    page.wait_for_function("!!document.querySelector('#page-header .page-headline') && "
                           "document.querySelector('#page-header .page-headline').textContent.length > 20")
    headline = page.locator("#page-header .page-headline")
    assert headline.is_visible()
    assert re.search(r"\d", headline.inner_text()), "the headline quotes a number from the API"
    row = page.locator("#page-body .kpi-row").first
    row.wait_for()
    tiles = row.locator(":scope > .kpi-tile")
    assert 1 <= tiles.count() <= 4
    notes = page.locator("details.details--notes")
    assert notes.count() == 1 and notes.get_attribute("open") is None  # data notes collapsed
    page.wait_for_load_state("networkidle")
    visible = page.locator("#page-header").inner_text() + "\n" + page.locator("#page-body").inner_text()
    hidden = page.locator("#page-body").text_content() + (notes.text_content() or "")
    for text in (visible, hidden):
        assert not re.search(r"\bBR\d{2}\b", text)
        assert not SNAKE_IDS.search(text), SNAKE_IDS.search(text).group(0)
        assert not re.search(r"\b(agent|Claude|model-generated|LLM|mart|dbt)\b", text, re.IGNORECASE)
    assert page.locator(".pa-caveats").count() == 0
    assert "Caveats from the API" not in visible
    live.assert_clean()


def test_overview_tiles_chart_and_caveats(live):
    open_page(live, "overview")
    page = live.page
    tiles = page.locator(".kpi-tile")
    assert tiles.count() == 5
    for i in range(5):
        text = tiles.nth(i).inner_text()
        assert re.search(r"[▲▼▬] [+\-−]?[\d.]+( pp|%)", text), text  # arrow and sign, not colour alone
        assert "vs " in text and "Week " in text
    assert "price index" in tiles.nth(0).inner_text()
    assert re.search(r"BR05|assumed", tiles.filter(has_text="Online share").inner_text())  # channel caveat on the tile
    assert tiles.nth(0).locator("svg[role=img]").count() == 1  # sparkline
    assert page.locator("#page-body a[href='#/alerts']").filter(has_text="Review open alerts").count() == 1
    assert page.locator(".kpi-row > .kpi-tile").count() == 4  # at most 4 tiles in the first row
    assert "Online share" in page.locator(".side-stack .kpi-tile").inner_text()
    headline = page.locator("#page-header .page-headline").inner_text()
    assert headline.startswith("Sales ") and "2020-W38" in headline  # sentence from the API values
    assert "Data as of 2020-09-22" in page.locator("#page-body").inner_text()
    toggle = page.locator(".chart__toggle").first
    toggle.click()
    assert page.locator(".chart__table table").first.is_visible()


def test_overview_error_state_has_retry(live):
    live.page.route("**/api/overview*", lambda route: route.fulfill(
        status=503, content_type="application/json",
        body='{"error":{"code":"warehouse_missing","message":"Warehouse is missing","hint":"Run dbt build"}}'))
    live.goto("", hash_="#/overview", mock=False)
    alert = live.page.locator("#page-body [role=alert]")
    alert.wait_for()
    assert "Warehouse is missing" in alert.inner_text() and "Run dbt build" in alert.inner_text()
    live.page.unroute("**/api/overview*")
    alert.get_by_role("button", name="Retry").click()
    live.page.wait_for_selector(".kpi-tile")


def test_trends_filters_sync_hash_and_show_channel_caveat(live):
    open_page(live, "trends")
    page = live.page
    page.select_option("#tr-dim", "sales_channel")
    page.wait_for_function("location.hash.includes('dim=sales_channel')")
    page.wait_for_selector(".chart-legend__item")
    assert "channel code that is assumed" in page.locator("#page-body .chart-card").first.inner_text()
    assert "Store" in page.locator("#page-header .page-headline").inner_text() or "Online" in page.locator(
        "#page-header .page-headline").inner_text()
    assert "Largest change" in page.locator("#page-body table", has_text="Summary per series").inner_text()
    page.locator(".chart__toggle").click()
    assert page.locator(".chart__table table").is_visible()
    page.select_option("#tr-metric", "active_customers")
    page.wait_for_function("location.hash.includes('metric=active_customers')")
    assert page.locator("#tr-grain option[value=day]").is_disabled()
    assert "cannot be added up" in page.locator("#tr-grain-note").inner_text()
    live.assert_clean()


def test_trends_adjusts_impossible_link_and_shows_api_refusal(live):
    open_page(live, "trends", "?metric=active_customers&grain=day")
    assert "Filters adjusted" in live.page.locator("#page-body").inner_text()
    assert "grain=week" in live.page.evaluate("location.hash")
    live.assert_clean()
    live.page.route("**/api/trends*", lambda route: route.fulfill(
        status=400, content_type="application/json",
        body='{"error":{"code":"refused","message":"No daily series for this metric","hint":"Use week or month"}}'))
    live.page.fill("#tr-start", "2020-06-01")
    alert = live.page.locator("#page-body [role=alert]")
    alert.wait_for()
    assert "No daily series" in alert.inner_text() and "Use week or month" in alert.inner_text()
    assert alert.get_by_role("button", name="Retry").count() == 1
    assert live.page.locator("#tr-metric").is_visible()  # the filters stay usable


def test_customers_segments_and_cohort(live):
    open_page(live, "customers")
    page = live.page
    assert page.locator("[data-dim]").count() == 4
    assert "channel code that is assumed" in page.locator("[data-dim=preferred_channel]").inner_text()
    assert page.locator("#page-body .kpi-row > .kpi-tile").count() == 4
    assert "most active customers" in page.locator("#page-header .page-headline").inner_text()
    month = page.get_by_role("button", name=re.compile("Last complete month"))
    month.click()
    assert month.get_attribute("aria-pressed") == "true"
    assert "last complete month" in page.locator("[data-dim=age_band]").inner_text().lower()
    assert page.locator("#page-header .page-headline").inner_text().startswith("In 20")
    body = page.locator("#page-body").text_content()
    assert "active customers in month k / cohort size" in body and "not counted as new" in body
    assert page.locator("[data-cohort] rect.pa-hatch").count() > 0
    assert "(partial month)" in page.locator("[data-cohort] svg").evaluate("e => e.innerHTML")
    page.locator("[data-cohort] .chart__toggle").click()
    assert "(partial)" in page.locator("[data-cohort] .chart__table").inner_text()
    live.assert_clean()


def test_products_sorting_changes_order(live):
    open_page(live, "products")
    ids = live.page.locator("#top-out tbody tr td:nth-child(2)")
    before = ids.all_inner_texts()
    assert before and all(re.fullmatch(r"\d{10}", i) for i in before)
    live.page.locator("#top-out button[data-key=product_name]").click()
    assert ids.all_inner_texts() != before
    assert live.page.locator("#top-out th[aria-sort=ascending]").inner_text().startswith("Name")
    page = live.page
    assert page.locator("#page-body .kpi-row > .kpi-tile").count() == 4
    assert "Best seller" in page.locator("#page-body .kpi-row").inner_text()
    assert "top 1% of articles" in page.locator("#page-header .page-headline").inner_text()
    notes = page.locator("details.details--notes").text_content()
    assert "launch date is unknown" in notes  # lifecycle caveat reaches the data notes panel
    live.assert_clean()


def test_products_search_and_similar(live):
    open_page(live, "products")
    page = live.page
    page.fill("#search-q", "black dress")
    page.keyboard.press("Enter")
    page.wait_for_selector("#search-results .pa-card", timeout=SEARCH_TIMEOUT)
    assert page.locator("#search-results .pa-card").count() >= 5
    assert page.locator("#search-results img").count() == 0
    assert page.locator("#search-colour_group").is_enabled()
    page.locator("#search-results .pa-card button").first.click()
    page.wait_for_selector("#similar-results .pa-card", timeout=SEARCH_TIMEOUT)
    assert "Similar to" in page.locator("#similar-results h3").inner_text()
    assert not HEX64.search(page.content())
    live.assert_clean()


def test_recommendations_customer_picker(live):
    open_page(live, "recommendations")
    page = live.page
    picks = page.locator("button[data-customer]")
    assert picks.count() == 12
    assert all(re.fullmatch(r"[0-9a-f]{8}", p.get_attribute("data-customer")) for p in picks.all())
    second = picks.nth(1).get_attribute("data-customer")
    picks.nth(1).click()
    page.wait_for_selector(f"h3:has-text('Customer {second}')")
    assert f"customer={second}" in page.evaluate("location.hash")
    items = page.locator("li[data-rank]")
    assert items.count() == 12
    for text in items.all_inner_texts():
        assert re.search(r"Why: (Repurchase|Bought together|Age-band popularity|Popularity)", text), text
    body = page.locator("#page-body").inner_text()
    assert "small synthetic sample" in body and "measured offline" in body  # the honest trust note, plain words
    assert "Quality alert" in body and "channel mapping assumed" in body
    assert "offline" in page.locator("#page-body .kpi-row > .kpi-tile").first.inner_text()  # note next to MAP@12
    assert "highest MAP@12" in page.locator("#page-header .page-headline").inner_text()
    assert page.locator("#page-body a[href='#/alerts']").count() == 1
    assert page.locator("[data-eval-table] tbody tr").count() == 5
    page.select_option("#reco-by", "customer_type")
    assert page.locator("[data-eval-table] tbody tr").count() == 10
    assert page.locator("#reco-segment").is_visible()
    live.assert_clean()


def test_keyboard_overview(live):
    open_page(live, "overview")
    tab_to(live.page, ".chart__toggle")
    live.page.keyboard.press("Enter")
    assert live.page.locator(".chart__table table").first.is_visible()
    tab_to(live.page, "#page-body a[href='#/alerts']")


def test_keyboard_trends(live):
    open_page(live, "trends")
    for control in ("#tr-domain", "#tr-metric", "#tr-grain", "#tr-dim"):
        tab_to(live.page, control)
    live.page.keyboard.press("ArrowDown")  # native select: next split
    live.page.keyboard.press("Tab")
    live.page.wait_for_function("location.hash.includes('dim=')")
    tab_to(live.page, ".chart__toggle")


def test_keyboard_customers(live):
    open_page(live, "customers")
    tab_to(live.page, "button[data-period=month]")
    live.page.keyboard.press("Enter")
    assert live.page.locator("button[data-period=month]").get_attribute("aria-pressed") == "true"
    tab_to(live.page, "[data-cohort] rect.chart__mark", limit=400)
    live.page.keyboard.press("ArrowRight")
    assert "M1" in live.page.evaluate("document.activeElement.getAttribute('aria-label')")


def test_keyboard_products(live):
    open_page(live, "products")
    tab_to(live.page, "#top-type")
    tab_to(live.page, "#top-out button[data-key=units]")
    live.page.keyboard.press("Enter")
    assert live.page.locator("#top-out th[aria-sort=ascending]").inner_text().startswith("Units")
    tab_to(live.page, "#search-q")
    live.page.keyboard.type("sweater")
    live.page.keyboard.press("Enter")
    live.page.wait_for_selector("#search-results .pa-card", timeout=SEARCH_TIMEOUT)
    tab_to(live.page, "#search-results .pa-card button")


def test_keyboard_recommendations(live):
    open_page(live, "recommendations")
    tab_to(live.page, "#reco-by")
    tab_to(live.page, "button[data-customer]")
    live.page.keyboard.press("Tab")
    chosen = live.page.evaluate("document.activeElement.dataset.customer")
    live.page.keyboard.press("Space")
    live.page.wait_for_selector(f"h3:has-text('Customer {chosen}')")
