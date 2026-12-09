"""Question board, Review desk, Semantic catalog, Platform, Alerts and Ask AI against the REAL portal.

Numbers shown on screen are compared with the API answers read here with urllib (no business maths in the browser).
Run: uv run pytest tests/ui/test_pages_b.py -q
"""
from __future__ import annotations

import json
import re
import urllib.request

import pytest

pytestmark = pytest.mark.ui

HEX64 = re.compile(r"\b[0-9a-f]{64}\b", re.IGNORECASE)
MINUS = "−"
REPORT = "2026-12-07-assortment-review-2020-08.md"

# slug -> (hash, selector that proves the real content arrived)
PAGES = {
    "question-board": ("#/question-board", "[data-role='waterfall'] svg"),
    "review-desk": ("#/review-desk", ".rd-list .report-card"),
    "review-detail": (f"#/review-desk?report={REPORT}", "#rd-evidence tbody tr"),
    "semantic-catalog": ("#/semantic-catalog", ".sc-lineage li"),
    "platform": ("#/platform", ".kpi-tile"),
    "alerts": ("#/alerts?as_of=2020-04-05", ".al-card"),
}


def api(base: str, path: str) -> dict:
    with urllib.request.urlopen(base + path.lstrip("/"), timeout=90) as response:
        return json.load(response)


def open_page(portal, hash_: str, selector: str) -> None:
    portal.goto("", hash_=hash_, mock=False)
    portal.page.wait_for_selector(selector, timeout=60_000, state="attached")


def body_text(portal) -> str:
    return portal.page.locator("body").inner_text()


# Visible text must not carry rule codes, tooling words or snake_case metric ids. Exempt on purpose: the report text and
# its evidence table on the Review desk (the document under review), the catalog lineage list (model and column names
# are what it shows) and code samples. Ask AI may name the API-key variable, only inside its collapsed admin note.
EXEMPT = "#page-body .rd-body, #page-body #rd-evidence, #page-body .sc-lineage, #page-body code"
BANNED = re.compile(r"\bBR0\d\b|\bagents?\b|\bClaude\b", re.IGNORECASE)


def visible_text(portal) -> str:
    """Rendered text of the page minus the exempt regions (inner_text ignores closed <details> content)."""
    return portal.page.evaluate(
        """sel => { const hidden = [...document.querySelectorAll(sel)].filter(e => !e.hidden);
                    hidden.forEach(e => { e.hidden = true; });
                    const text = document.body.innerText;
                    hidden.forEach(e => { e.hidden = false; });
                    return text; }""", EXEMPT)


def metric_ids(base: str) -> set[str]:
    return {m["id"] for m in api(base, "api/catalog")["data"]["metrics"] if "_" in m["id"]}


def signed(value: float) -> str:
    digits = f"{abs(value):,.0f}" if float(value).is_integer() else f"{abs(value):,.2f}"
    return ("+" if value > 0 else MINUS if value < 0 else "") + digits


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_loads_clean_and_shows_no_full_ids(live, name):
    hash_, selector = PAGES[name]
    open_page(live, hash_, selector)
    live.assert_clean()
    assert not HEX64.search(body_text(live))
    assert "Data as of 2020-09-22" in body_text(live)
    live.screenshot(f"redesign-{name}-1280")


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_follows_the_v02_layout(live, name):
    """Headline sentence, at most 4 tiles in the first KPI row, data notes in the shell, plain words."""
    hash_, selector = PAGES[name]
    open_page(live, hash_, selector)
    page = live.page
    page.wait_for_function("(document.querySelector('.page-headline') || {}).textContent", timeout=60_000)
    headline = page.locator(".page-headline").inner_text()
    assert len(headline) > 30 and headline.endswith(".")
    rows = page.locator("#page-body .kpi-row")
    assert rows.count() >= 1 and rows.first.locator(":scope > .kpi-tile").count() <= 4
    assert page.locator("#page-body .pb-notes, #page-body [aria-label^='Caveats']").count() == 0
    if name != "platform":  # every other page's API sends caveat sentences; the shell shows them collapsed
        assert page.locator("#data-banner details").count() >= 1, "data notes panel"
    text = visible_text(live)
    assert not BANNED.search(text), BANNED.search(text)
    ids = [i for i in metric_ids(live.base) if re.search(rf"\b{i}\b", text)]
    assert not ids, ids


@pytest.mark.parametrize("name", sorted(PAGES))
def test_no_horizontal_scroll_at_390(live_mobile, name):
    hash_, selector = PAGES[name]
    open_page(live_mobile, hash_, selector)
    overflow = live_mobile.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    live_mobile.screenshot(f"redesign-{name}-390")
    assert overflow <= 0
    live_mobile.assert_clean()


def test_question_board_numbers_equal_the_api(live):
    run = api(live.base, "api/questions/run?tree=why_sales_changed&period_type=week")["data"]
    open_page(live, "#/question-board", "[data-role='waterfall'] svg")
    page = live.page
    assert run["tree"]["question"] in body_text(live)
    assert "Contributions add up to the total change" in body_text(live)
    top = max(run["kpi_split"]["drivers"], key=lambda d: abs(d["explains_pct"]))
    headline = page.locator(".page-headline").inner_text()
    assert top["driver"].replace("_", " ") in headline and f"{top['explains_pct']:.1f}%" in headline

    page.click("summary:has-text('Drivers as a table')")  # tables sit in collapsed panels under each chart
    page.evaluate("document.querySelectorAll('#page-body details').forEach(d => { d.open = true; })")

    drivers = page.locator("table:has(caption:text-matches('^Drivers of the change')) tbody tr")
    assert drivers.count() == len(run["kpi_split"]["drivers"])
    for i, driver in enumerate(run["kpi_split"]["drivers"]):
        cells = drivers.nth(i).locator("td").all_inner_texts()
        assert cells[3] == signed(driver["contribution"])
        shown = float(cells[4].replace(MINUS, "-").rstrip("%"))
        assert abs(shown - driver["explains_pct"]) <= 0.05 + 1e-9

    for branch in run["branches"]:
        title = branch["dimension"].replace("_", " ").capitalize()
        rows = page.locator(f"table:has(caption:text-is('{title}: top drivers')) tbody tr")
        assert rows.count() == len(branch["top_drivers"])
        first = branch["top_drivers"][0]
        assert rows.first.locator("th").inner_text() == str(first["value"])
        assert rows.first.locator("td").nth(2).inner_text() == signed(first["change"])

    reco = page.locator("label.qb-tree--off")
    assert reco.count() == 1 and reco.locator("input").is_disabled()
    assert "no daily grain" in reco.inner_text()
    notes = page.locator("#data-banner").text_content()
    for caveat in api(live.base, "api/questions/run?tree=why_sales_changed&period_type=week")["meta"]["caveats"]:
        assert caveat in notes  # the API caveat sentences, unchanged, in the collapsed data notes
    assert not re.search(r"\bBR\d{2}\b", notes)


def test_question_board_explains_skipped_dimensions_and_validates_periods(live):
    open_page(live, "#/question-board?tree=why_assortment_concentration_changed", "text=Dimensions not split")
    assert "non-additive" in body_text(live)
    live.page.fill("#qb-p1", "last week")
    live.page.click("button:has-text('Run question')")
    assert "Use a period label" in live.page.locator(".pb-err").inner_text()
    live.assert_clean()


def test_review_desk_list_detail_and_disabled_control(live):
    reports = api(live.base, "api/reports")["data"]["reports"]
    open_page(live, "#/review-desk", ".rd-list .report-card")
    page = live.page
    assert page.locator(".report-card").count() == len(reports) >= 6
    drafts = sum(r["status"] == "draft" for r in reports)
    assert f"{drafts} are drafts" in page.locator(".page-headline").inner_text()
    assert "produced by the analysis workflows" in body_text(live)
    page.click(f"a[href='#/review-desk?report={REPORT}'] >> nth=0")
    page.wait_for_selector("#rd-evidence tbody tr", timeout=60_000)
    detail = api(live.base, f"api/reports/{REPORT}")["data"]
    assert page.locator("#rd-evidence tbody tr").count() == len(detail["evidence"])
    assert page.locator("#rd-evidence tbody tr:has-text('PASS')").count() == len(detail["evidence"])
    assert page.locator("button:has-text('Mark reviewed')").is_disabled()
    assert "not a security boundary" in body_text(live)

    chip = page.locator("button.rd-ref", has_text="E5").first
    chip.focus()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "ev-E5"
    live.assert_clean()


def test_review_desk_escapes_malicious_content(live):
    evil = "<img src=x onerror=\"window.__pwned=1\">"
    body = (f"# {evil}\n\n<script>window.__pwned=1</script>\n\n- **{evil}** [click](javascript:window.__pwned=1)\n\n"
            f"| a | b |\n|---|---|\n| {evil} | `x` [E1] |\n")
    meta = {"data_through": "2020-09-22", "caveats": []}
    detail = {"data": {"file": "evil.md", "front_matter": {"title": evil, "status": "draft", "skill": evil},
                       "evidence": [{"id": "E1", "tool": evil, "args": {"a": evil}, "path": evil, "value": 1, "display": evil}],
                       "body": body, "review_enabled": False,
                       "precheck": {"ok": False, "errors": [f"line 3: {evil}"], "warnings": [], "reran": True, "summary": evil}},
              "meta": meta}
    live.page.route("**/api/reports/evil.md", lambda route: route.fulfill(content_type="application/json", body=json.dumps(detail)))
    open_page(live, "#/review-desk?report=evil.md", "#rd-evidence tbody tr")
    page = live.page
    page.wait_for_timeout(300)
    assert page.evaluate("window.__pwned") is None
    assert page.locator("#page-body img, #page-body script").count() == 0
    assert page.locator("#page-body a[href^='javascript']").count() == 0
    assert evil in page.locator(".rd-body").inner_text()


def test_catalog_search_filters_and_lineage(live):
    open_page(live, "#/semantic-catalog", ".sc-lineage li")
    page = live.page
    page.fill("#sc-q", "online share")
    assert page.locator(".sc-item").count() >= 1
    page.locator(".sc-item[data-id='sales.online_share']").click()
    page.wait_for_selector(".sc-lineage li[data-kind='source']")
    chain = api(live.base, "api/catalog/lineage/sales/online_share")["data"]["chain"]
    page.wait_for_function("n => document.querySelectorAll('.sc-lineage li').length === n", arg=len(chain))
    assert "Assumed, not confirmed" in body_text(live)
    page.fill("#sc-q", "zzzz-nothing")
    assert "No metric matches" in body_text(live)
    page.click("[role=tab]:has-text('Business rules')")
    assert "assumed, not confirmed" in body_text(live) and "Proposed" in body_text(live)
    page.click("[role=tab]:has-text('Glossary')")
    page.fill("#sc-gq", "visit")
    assert page.locator("dt:has-text('Visit')").count() >= 1
    live.assert_clean()


def test_platform_lineage_nodes_and_table_alternative(live):
    lineage = api(live.base, "api/platform")["data"]["lineage"]
    open_page(live, "#/platform", ".kpi-tile")
    page = live.page
    page.click("[role=tab]:has-text('Lineage')")
    page.wait_for_selector(".pl-node")
    assert page.locator(".pl-node").count() == len(lineage["nodes"])
    for domain in {n["domain"] for n in lineage["nodes"] if n["domain"]}:
        assert page.locator(f".pl-node rect.pl-fill--{domain}").count() >= 1, domain
    page.locator(".pl-node").first.focus()
    assert page.locator(".pl-tip").is_visible()
    page.click("summary:has-text('as a table')")
    assert page.locator("table:has(caption:has-text('Lineage as a table')) tbody tr").count() == len(lineage["nodes"])
    live.screenshot("platform-lineage-1280")
    page.click("[role=tab]:has-text('Data files')")
    assert "no real-data snapshot" in body_text(live)
    assert not HEX64.search(body_text(live))
    live.assert_clean()


def test_alerts_replay_shows_causes_and_rule_states(live):
    data = api(live.base, "api/alerts?as_of=2020-04-05")["data"]
    open_page(live, "#/alerts?as_of=2020-04-05", ".al-card")
    page = live.page
    for rule in ("A5", "A9"):
        cards = page.locator(f".al-cards .al-card[data-rule='{rule}']")
        assert cards.count() == sum(a["rule"] == rule for a in data["alerts"]) >= 1
        # Cards are built detached, so each chart is drawn one animation frame after the card appears.
        cards.first.locator("[data-role='drivers'] svg").first.wait_for()
        assert "Suggested action" in cards.first.inner_text()
        assert cards.first.locator("[data-role='board-link']").count() == 1  # each alert ends with one action
    assert page.locator("[data-rule-status]").count() == 6
    assert "Quiet" in page.locator("[data-rule-status='A8']").inner_text()
    assert "Alerts as of 2020-04-05" in body_text(live)
    need = [a for a in data["alerts"] if a["severity"] != "info"]
    assert page.locator(".page-headline").inner_text().startswith(f"{len(need)} alerts need attention as of 2020-04-05")
    link = page.locator(".al-card[data-rule='A9'] [data-role='board-link']").first
    assert "tree=why_online_share_changed" in link.get_attribute("href")
    live.assert_clean()
    link.click()
    page.wait_for_selector("text=Why did online share change", timeout=60_000)
    assert page.input_value("#qb-p1").startswith("2020-W")


def test_alerts_bad_date_shows_the_api_message(live):
    open_page(live, "#/alerts", "[data-role='asof-statement']")
    live.page.fill("#al-date", "2030-01-01")
    live.page.click("button:has-text('Show alerts')")
    live.page.wait_for_function("document.querySelector('.pb-err').textContent.includes('after the end of the data')")
    live.page.click("button:has-text('Latest')")
    live.page.wait_for_selector("[data-role='asof-statement']")


def test_ask_ai_not_configured_never_calls_the_api(live):
    calls: list[str] = []
    live.page.on("request", lambda r: calls.append(r.url) if "/api/ask" in r.url else None)
    live.goto("", hash_="#/overview", mock=False)
    # The shell hides the route without a key, so render the page module itself against the real /api/status.
    live.page.evaluate("""() => {
        const el = document.createElement('div'); el.id = 'ai-probe'; document.body.appendChild(el);
        return window.Pages['ask-ai'].load({Api: window.Api, UI: window.UI, setMeta() {}, setHeadline(t) { window.__aiHeadline = t; },
                                            isCurrent: () => true}, el);
    }""")
    panel = live.page.locator("#ai-probe [data-role='not-configured']")
    assert "ANTHROPIC_API_KEY" in panel.text_content()  # only in the collapsed note for administrators
    assert "ANTHROPIC" not in panel.inner_text() and "language-model service" in panel.inner_text()
    assert "cannot see individual customers" in live.page.evaluate("window.__aiHeadline")
    assert live.page.locator("#ai-probe textarea").count() == 0
    assert not calls


def test_ask_ai_configured_path_with_fake_api(live):
    def status(route):
        payload = route.fetch().json()
        payload["data"]["ask_ai"] = {"configured": True, "model": "fake-model", "daily_limit": 50, "used_today": 0}
        route.fulfill(content_type="application/json", body=json.dumps(payload))

    answer = {"data": {"answer": "Online share was 30.8% <img src=x onerror=window.__pwned=1>",
                       "tools_called": [{"name": "query_metrics", "args": {"metrics": ["online_share"]}, "error": False}],
                       "steps": 2, "model": "fake-model", "stopped": "end_turn", "truncated": False,
                       "usage": {"input_tokens": 3210, "output_tokens": 180}, "latency_s": 4.2,
                       "status": {"configured": True, "model": "fake-model", "daily_limit": 50, "used_today": 1}},
              "meta": {"data_through": "2020-09-22", "caveats": ["The answer was written by an AI model."]}}
    live.page.route("**/api/status", status)
    live.page.route("**/api/ask", lambda route: route.fulfill(content_type="application/json", body=json.dumps(answer)))
    open_page(live, "#/ask-ai", "#ai-q")
    page = live.page
    assert "verify important numbers" in body_text(live)
    assert "50 of 50 questions left" in body_text(live)
    page.click("button:has-text('Ask') >> nth=-1")
    assert "Type a question first" in body_text(live)
    page.fill("#ai-q", "What was the online share?")
    page.click("form button[type=submit]")
    page.wait_for_selector("[data-role='answer']")
    assert "30.8%" in page.locator("[data-role='answer']").inner_text()
    assert page.evaluate("window.__pwned") is None and page.locator("#page-body img").count() == 0
    assert "query_metrics" in page.locator(".ai-trace").text_content()
    assert "fake-model" not in body_text(live)
    assert "3,210 input" in page.locator("[data-role='usage']").inner_text()
    assert "49 of 50 questions left" in body_text(live)
    live.screenshot("redesign-ask-ai-1280")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0
    live.screenshot("redesign-ask-ai-390")
    live.assert_clean()
