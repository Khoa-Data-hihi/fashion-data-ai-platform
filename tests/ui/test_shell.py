"""Shell tests on the REAL app: grouped sidebar, select under 640 px, menu drawer, skip link, keyboard, status and data notes.

Run: uv run pytest tests/ui -q -m ui
"""
from __future__ import annotations

import json
import re

import pytest

pytestmark = pytest.mark.ui

# slug, label, selector that exists only once the page's real data has rendered (sidebar order)
TABS = [
    ("overview", "Overview", ".kpi-tile"),
    ("trends", "Trends", ".chart-card svg[role=img]"),
    ("customers", "Customers", "[data-cohort] svg[role=img]"),
    ("products", "Products", "#top-out table"),
    ("recommendations", "Recommendations", "li[data-rank]"),
    ("question-board", "Question board", "[data-role='waterfall'] svg"),
    ("review-desk", "Review desk", ".rd-list .report-card"),
    ("alerts", "Alerts", "h2"),
    ("semantic-catalog", "Semantic catalog", ".sc-lineage li"),
    ("platform", "Platform", ".kpi-tile"),
]
LABELS = [t[1] for t in TABS]
GROUPS = {
    "Dashboard": ["Overview", "Trends", "Customers", "Products"],
    "Ask & actions": ["Recommendations", "Question board", "Review desk", "Alerts"],
    "Data architecture": ["Semantic catalog", "Platform"],
}
NAV = "#tab-nav a.nav-link"


def nav_groups(portal) -> dict[str, list[str]]:
    return portal.page.evaluate(
        """() => Object.fromEntries(Array.from(document.querySelectorAll('#tab-nav .nav-group')).map(g =>
             [g.querySelector('.nav-group__title').textContent,
              Array.from(g.querySelectorAll('a.nav-link')).map(a => a.textContent)]))""")


def open_shell(portal, hash_: str = "") -> None:
    portal.goto("", hash_=hash_, mock=False)


def wait_title(portal, label: str) -> None:
    portal.page.wait_for_function("t => document.querySelector('h1').textContent === t", arg=label)


def test_sidebar_groups_in_order_and_ask_ai_hidden(live):
    open_shell(live)
    live.page.wait_for_selector(".kpi-tile")
    groups = nav_groups(live)
    assert list(groups) == list(GROUPS)  # three groups, fixed order, sentence-case titles
    assert groups == GROUPS  # no API key: Ask AI hidden
    assert live.page.locator(NAV).all_inner_texts() == LABELS
    assert live.page.locator("#tab-nav").get_attribute("aria-label") == "Main"
    for title in live.page.locator(".nav-group__title").all_inner_texts():
        assert title == title[0].upper() + title[1:].lower()  # sentence case
        assert title != title.upper()  # not an all-caps eyebrow
    assert live.page.locator("#page-pick").is_hidden()  # the select is for < 640 px only
    live.assert_clean()


def test_ask_ai_route_shows_not_configured_panel(live):
    posts = []
    live.page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    open_shell(live, "#/ask-ai")
    live.page.wait_for_selector("#page-body [data-role='not-configured']")
    assert live.page.url.endswith("#/ask-ai") and live.page.locator("h1").inner_text() == "Ask AI"
    assert live.page.locator(NAV).all_inner_texts() == LABELS
    assert not posts
    live.screenshot("ask-ai-not-configured")
    live.assert_clean()


def test_ask_ai_tab_shown_when_configured(live):
    def configured(route):
        body = route.fetch().json()
        body["data"]["ask_ai"] = {"configured": True, "model": "fake-model", "daily_limit": 50, "used_today": 0}
        route.fulfill(content_type="application/json", body=json.dumps(body))

    live.page.route("**/api/status*", configured)
    open_shell(live)
    live.page.wait_for_selector(".kpi-tile")
    groups = nav_groups(live)
    assert groups["Ask & actions"] == [*GROUPS["Ask & actions"], "Ask AI"]
    assert groups["Dashboard"] == GROUPS["Dashboard"] and groups["Data architecture"] == GROUPS["Data architecture"]
    live.page.click("#tab-nav a[data-tab='ask-ai']")
    wait_title(live, "Ask AI")
    live.page.wait_for_selector("#ai-q")
    live.assert_clean()


@pytest.mark.parametrize("slug,label,ready", TABS)
def test_every_tab_navigates_and_renders(live, slug, label, ready):
    open_shell(live)
    live.page.wait_for_selector(".kpi-tile")
    live.page.click(f"#tab-nav a[data-tab='{slug}']")
    wait_title(live, label)
    live.page.wait_for_selector(f"#page-body {ready}", timeout=60_000, state="attached")
    live.page.wait_for_load_state("networkidle")
    assert live.page.url.split("#")[1].split("?")[0] == f"/{slug}"  # pages may add their filters
    assert live.page.locator("#tab-nav a[aria-current='page']").inner_text() == label
    assert live.page.locator("#tab-nav a[aria-current='page']").count() == 1
    assert label in live.page.title()
    live.assert_clean()


def test_status_said_once_and_data_notes_collapsed(live):
    open_shell(live)
    live.page.wait_for_selector(".kpi-tile")
    status = live.page.locator("#page-header .asof").inner_text()
    assert "Data as of 2020-09-22" in status and "Synthetic sample" in status
    assert "\u00b7" not in status  # no middle-dot meta string
    body = live.page.locator("main").inner_text()
    assert body.count("Synthetic sample") == 1
    notes = live.page.locator("#data-banner details")
    assert notes.count() == 1 and notes.get_attribute("open") is None  # collapsed by default
    summary = live.page.locator("#data-banner summary").inner_text()
    assert re.match(r"Data notes for this page \(\d+\)", summary)  # the count is visible while collapsed
    live.page.click("#data-banner summary")
    assert live.page.locator("#data-banner .caveat").first.is_visible()


def test_banner_accepts_string_and_object_caveats(live):
    open_shell(live)
    long = "CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed. " + "x" * 100
    out = live.page.evaluate(
        """long => { const b = window.UI.dataBanner({caveats: [long, 'Plain note', {rule: 'BR08', text: 'censored'}]});
                 return {summary: b.querySelector('summary').textContent,
                         items: Array.from(b.querySelectorAll('.caveat')).map(c => c.textContent)}; }""", long)
    items = out["items"]
    assert len(items) == 3 and "(3)" in out["summary"] and "BR05" in out["summary"] and "BR08" in out["summary"]
    assert "BR05" in items[0] and long in items[0]  # full text inside the panel
    assert "Plain note" in items[1]
    assert "BR08" in items[2] and "censored" in items[2]
    assert not any("undefined" in c for c in items)
    assert live.page.evaluate("window.UI.dataBanner({}) === null")


def test_unknown_route_redirects_to_overview(live):
    open_shell(live, "#/nope")
    live.page.wait_for_function("location.hash === '#/overview'")
    wait_title(live, "Overview")


def test_skip_link_moves_focus_to_main(live):
    open_shell(live, "#/trends")
    live.page.wait_for_selector("select[name='grain']")
    live.page.keyboard.press("Tab")
    assert live.page.evaluate("document.activeElement.className") == "skip-link"
    live.page.keyboard.press("Enter")
    live.page.wait_for_load_state("networkidle")
    assert live.page.evaluate("document.activeElement.id") == "main"
    assert "#/trends" in live.page.url  # skipping must not leave the page


def test_keyboard_only_tab_navigation(live):
    open_shell(live)
    live.page.wait_for_selector(".kpi-tile")
    live.page.focus(".sidebar__brand")
    live.page.keyboard.press("Tab")  # first nav link (Overview)
    live.page.keyboard.press("Tab")  # Trends
    assert live.page.evaluate("document.activeElement.textContent") == "Trends"
    live.page.keyboard.press("ArrowDown")  # arrows move inside the sidebar too
    assert live.page.evaluate("document.activeElement.textContent") == "Customers"
    live.page.keyboard.press("ArrowUp")
    live.page.keyboard.press("Enter")
    wait_title(live, "Trends")
    assert live.page.evaluate("document.activeElement.id") == "page-title"  # focus moves to the new page title
    # the page's filters are real selects reachable by keyboard (after the collapsed "Data notes" summary,
    # which is itself focusable): Tab a few times and expect to land on a select
    live.page.wait_for_selector("select[name='grain']")
    reached = []
    for _ in range(6):
        live.page.keyboard.press("Tab")
        reached.append(live.page.evaluate("document.activeElement.tagName"))
        if reached[-1] == "SELECT":
            break
    assert "SELECT" in reached, f"no select reached by Tab; focus went through {reached}"
    live.assert_clean()


def test_filter_change_updates_hash(live):
    open_shell(live, "#/trends")
    live.page.wait_for_selector(".chart-card svg[role=img]")
    live.page.select_option("select[name='grain']", "month")
    live.page.wait_for_function("location.hash.includes('grain=month')")
    live.page.wait_for_load_state("networkidle")
    live.assert_clean()


def test_shell_screenshots(live, live_mobile):
    for portal, name in ((live, "shell-desktop-1280"), (live_mobile, "shell-mobile-390")):
        open_shell(portal, "#/overview")
        portal.page.wait_for_selector(".kpi-tile")
        portal.page.wait_for_load_state("networkidle")
        portal.screenshot(name)
    assert live_mobile.page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_select_replaces_sidebar_under_640(live_mobile):
    open_shell(live_mobile, "#/overview")
    page = live_mobile.page
    page.wait_for_selector(".kpi-tile")
    assert page.locator("#sidebar").is_hidden() and page.locator("#nav-toggle").is_hidden()
    pick = page.locator("#page-pick")
    assert pick.is_visible() and pick.input_value() == "overview"
    assert page.locator("#page-pick optgroup").evaluate_all("gs => gs.map(g => g.label)") == list(GROUPS)
    assert page.locator("#page-pick option").all_inner_texts() == LABELS
    pick.select_option("customers")
    wait_title(live_mobile, "Customers")
    assert page.url.split("#")[1].split("?")[0] == "/customers"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    live_mobile.assert_clean()


def test_menu_drawer_between_640_and_1024(live_tablet):
    portal = live_tablet
    open_shell(portal, "#/overview")
    page = portal.page
    page.wait_for_selector(".kpi-tile")
    toggle = page.locator("#nav-toggle")
    assert toggle.is_visible() and page.locator("#page-pick").is_hidden()
    assert not page.locator("#tab-nav a[data-tab='trends']").is_visible()
    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "true"
    page.wait_for_function("document.activeElement && document.activeElement.matches('#tab-nav a')")
    page.keyboard.press("Escape")
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    page.click("#tab-nav a[data-tab='trends']")
    wait_title(portal, "Trends")
    assert toggle.get_attribute("aria-expanded") == "false"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    portal.assert_clean()


def test_products_cards_and_filters_screenshot(live):
    open_shell(live, "#/products")
    live.page.wait_for_selector("#search-colour_group:enabled", timeout=60_000)  # filled before any search
    assert live.page.locator("#search-colour_group option").count() > 1
    live.page.wait_for_selector("#top-out table")
    live.page.fill("#search-q", "black dress")
    live.page.press("#search-q", "Enter")
    live.page.wait_for_selector("#search-results .pa-card", timeout=120_000)
    live.page.wait_for_load_state("networkidle")
    live.screenshot("products-1280")
    live.assert_clean()


def test_redesign_screenshots(live, live_mobile):
    """Reference page at 1280 and 390 px, plus one inherited page at 1280 (var/screenshots/redesign-*.png)."""
    for portal, hash_, ready, name in (
        (live, "#/overview", ".kpi-tile svg[role=img]", "redesign-overview-1280"),
        (live_mobile, "#/overview", ".kpi-tile svg[role=img]", "redesign-overview-390"),
        (live, "#/customers", "[data-cohort] svg[role=img]", "redesign-customers-1280"),
    ):
        open_shell(portal, hash_)
        portal.page.wait_for_selector(ready, timeout=60_000)
        portal.page.wait_for_load_state("networkidle")
        portal.screenshot(name)
        portal.assert_clean()
