"""Chart library tests against js/charts-demo (fake 'demo values')."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.ui

# demo key -> expected number of <td> data cells in the table view (rows x value columns)
EXPECTED_CELLS = {
    "line": 19 * 3,
    "line-cropped": 19,
    "line-many": 19 * 7,
    "bar-h": 6,
    "bar-v": 5,
    "stacked": 3 * 3,
    "stacked-norm": 4 * 3,
    "heatmap": 4 * 6,
    "heatmap-div": 3 * 3,
    "waterfall": 6,
    "contribution": 5,
    "scatter": 24 * 3,  # group, x and y columns
}


@pytest.fixture()
def demo(portal):
    portal.goto("charts-demo.html", mock=False)
    return portal


@pytest.mark.parametrize("key,cells", EXPECTED_CELLS.items())
def test_chart_has_alt_text_and_table_toggle(demo, key, cells):
    card = demo.page.locator(f"[data-demo='{key}']")
    svg = card.locator(".chart svg[role='img']")
    assert svg.count() == 1
    label = svg.get_attribute("aria-label")
    assert label and len(label) > 20
    table = card.locator(".chart__table")
    toggle = card.locator("button.chart__toggle")
    opens_by_default = key in {"line-many"}
    assert table.is_visible() == opens_by_default
    if not opens_by_default:
        assert toggle.inner_text() == "Show data table" and toggle.get_attribute("aria-expanded") == "false"
        toggle.click()
    assert table.is_visible()
    assert toggle.inner_text() == "Hide data table" and toggle.get_attribute("aria-expanded") == "true"
    assert card.locator(".chart__table caption").count() == 1
    assert card.locator(".chart__table tbody td").count() == cells
    toggle.click()
    assert not table.is_visible()


def test_no_browser_errors_and_demo_label(demo):
    demo.assert_clean()
    assert demo.page.locator(".demo-tag").count() >= 12
    assert "demo values" in demo.page.locator(".demo-tag").first.inner_text().lower()


def test_sparkline_has_label(demo):
    svgs = demo.page.locator("[data-demo='sparkline'] svg[role='img']")
    assert svgs.count() == 2
    assert "points, from" in svgs.first.get_attribute("aria-label")


def test_heatmap_values_and_legend(demo):
    card = demo.page.locator("[data-demo='heatmap']")
    assert card.locator(".chart-legend__item").count() == 6  # sequential scale legend
    assert card.locator("svg rect[tabindex]").count() == 24
    assert card.locator("svg text.chart__cell-text").count() >= 20  # values inside cells


def test_stacked_segments_have_labels(demo):
    card = demo.page.locator("[data-demo='stacked']")
    assert card.locator(".chart-legend__item").count() == 3
    assert card.locator("svg .chart__mark").count() == 9


def test_more_than_five_series_requires_table_and_labels(demo):
    card = demo.page.locator("[data-demo='line-many']")
    assert card.locator(".chart__table").is_visible()
    assert card.locator("svg text.chart__label--direct").count() >= 3


def test_line_keyboard_tooltip_and_markers(demo):
    card = demo.page.locator("[data-demo='line']")
    overlay = card.locator("svg .chart__overlay")
    overlay.focus()
    assert card.locator(".chart__tooltip").is_visible()
    first = card.locator(".chart__tooltip-title").inner_text()
    demo.page.keyboard.press("ArrowLeft")
    assert card.locator(".chart__tooltip-title").inner_text() != first
    assert card.locator(".chart__tooltip-row").count() == 3
    assert card.locator("svg g[aria-label^='Annotation']").count() == 2
    assert "Summer sale starts" in card.locator(".chart__notes").inner_text()


def test_bar_keyboard_roving(demo):
    card = demo.page.locator("[data-demo='bar-h']")
    marks = card.locator("svg .chart__mark")
    assert marks.count() == 6
    marks.first.focus()
    demo.page.keyboard.press("ArrowDown")
    assert "Dress" in demo.page.evaluate("document.activeElement.getAttribute('aria-label')")
    assert card.locator(".chart__tooltip").is_visible()


def test_cropped_axis_is_disclosed(demo):
    assert "does not start at zero" in demo.page.locator("[data-demo='line-cropped'] .chart__notes").inner_text()


def test_responsive_no_horizontal_page_scroll_mobile(portal_mobile):
    portal_mobile.goto("charts-demo.html", mock=False)
    assert portal_mobile.page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    portal_mobile.assert_clean()
    portal_mobile.screenshot("charts-demo-mobile-390")


def test_chart_demo_screenshot_desktop(demo):
    demo.screenshot("charts-demo-desktop-1280")
