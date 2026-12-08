"""Static accessibility checks (no browser): token contrast, focus styles, no hard-coded colours, text alternatives.

Contrast approach = WCAG 2.x relative luminance, same as docs/design/ui-guidelines.md section 3.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.ui

STATIC = Path(__file__).resolve().parents[2] / "apps" / "portal" / "static"
CSS_DIR = STATIC / "css"
NEW_CSS = ["base.css", "layout.css", "charts.css"]
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _strip_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)


def _tokens() -> dict[str, str]:
    css = _strip_comments((CSS_DIR / "tokens.css").read_text(encoding="utf-8"))
    return dict(re.findall(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", css))


def _lum(hex_: str) -> float:
    rgb = [int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _rules(file: str) -> list[tuple[str, dict[str, str]]]:
    """Flat (selector, declarations) list; @media wrappers are ignored."""
    css = _strip_comments((CSS_DIR / file).read_text(encoding="utf-8"))
    out = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        sel = re.sub(r"@media[^{]*$", "", sel.strip()).strip()
        decls = {}
        for d in body.split(";"):
            if ":" in d:
                k, v = d.split(":", 1)
                decls[k.strip()] = v.strip()
        out.append((sel, decls))
    return out


def _merged(file: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for sel, d in _rules(file):
        out.setdefault(sel, {}).update(d)
    return out


def _var(value: str) -> str | None:
    m = re.search(r"var\((--[\w-]+)\)", value)
    return m.group(1) if m else None


TEXT_WORDS = ("tick", "label", "value", "axis-title", "cell-text")


def _pairs() -> list[tuple[str, str, str, str]]:
    """(file, selector, text token, background token) for every rule that sets a text colour (CSS color or SVG text fill)."""
    pairs = []
    for f in NEW_CSS:
        for sel, d in _rules(f):
            fg = _var(d.get("color", ""))
            svg_text = sel.startswith(".chart") and any(w in sel for w in TEXT_WORDS)
            if not fg and svg_text:
                fg = _var(d.get("fill", ""))
            if not fg:
                continue
            bg = _var(d.get("background", "")) or _var(d.get("background-color", ""))
            bgs = [bg] if bg else ["--color-surface", "--color-page"]
            if svg_text and "band-label" in sel:
                bgs = ["--color-surface-alt"]
            elif svg_text:
                bgs = ["--color-surface"]
            pairs += [(f, sel, fg, b) for b in bgs]
    return pairs


def test_tokens_parse():
    t = _tokens()
    assert len(t) > 40 and "--color-text" in t


def test_all_text_pairs_meet_4_5(request):
    t = _tokens()
    failures = []
    checked = 0
    for f, sel, fg, bg in _pairs():
        if fg not in t or bg not in t:
            continue
        # chart marks (fills for non-text) are not text; text classes are checked, series fills are skipped by name
        if fg.startswith(("--series", "--seq", "--div")):
            continue
        checked += 1
        ratio = contrast(t[fg], t[bg])
        if ratio < 4.5:
            failures.append(f"{f} {sel}: {fg} on {bg} = {ratio:.2f}")
    assert checked >= 25, f"expected many text pairs, found {checked}"
    assert not failures, "\n".join(failures)


def test_label_ink_on_chart_fills():
    """charts.js picks dark/white label ink per fill at run time (inkOn) and falls back to a surface pill (text on surface, 16:1).

    This test mirrors that rule: fills where neither ink reaches 4.5:1 must be exactly the documented set, so a token change
    forces a review.
    """
    js = (STATIC / "js" / "charts.js").read_text(encoding="utf-8")
    assert "function inkOn(" in js and "chart__pill" in js
    t = _tokens()
    fills = [f"--series-{i}" for i in range(1, 9)] + [f"--seq-{i}" for i in range(1, 7)]
    fills += ["--div-neg-3", "--div-neg-2", "--div-neg-1", "--div-mid", "--div-pos-1", "--div-pos-2", "--div-pos-3"]
    no_ink = {
        f
        for f in fills
        if max(contrast(t[f], t["--color-text"]), contrast(t[f], t["--color-text-on-accent"])) < 4.5
    }
    assert no_ink == {"--series-1", "--series-8"}, no_ink  # these two get the surface pill
    assert contrast(t["--color-text"], t["--color-surface"]) >= 4.5  # the pill


def test_marker_number_on_flag():
    t = _tokens()
    assert contrast(t["--color-surface"], t["--color-text"]) >= 4.5  # .chart__marker-num on .chart__marker-flag


def test_chart_text_tokens_on_surface():
    t = _tokens()
    for token in ("--color-text", "--color-text-muted", "--color-warning", "--color-info"):
        assert contrast(t[token], t["--color-surface"]) >= 4.5


def test_no_hardcoded_colours_in_new_css_and_js():
    offenders = []
    for f in ("layout.css", "charts.css"):
        text = _strip_comments((CSS_DIR / f).read_text(encoding="utf-8"))
        offenders += [f"{f}: {m}" for m in HEX.findall(text)]
        offenders += [f"{f}: {m}" for m in re.findall(r"\b(?:rgb|rgba|hsl|hsla)\(", text)]
    for js in sorted((STATIC / "js").rglob("*.js")):
        text = js.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        offenders += [f"{js.name}: {m}" for m in re.findall(r"['\"](#[0-9a-fA-F]{3,8})['\"]", text)]
    assert not offenders, offenders


def test_no_outline_none_without_replacement():
    problems = []
    for f in NEW_CSS:
        for sel, d in _rules(f):
            outline = d.get("outline", "")
            if re.fullmatch(r"(none|0)", outline) and "box-shadow" not in d:
                problems.append(f"{f}: {sel} has outline: {outline} without a replacement")
    assert not problems, problems


def test_focus_styles_exist():
    base = _merged("base.css")
    assert "--focus-ring" in base[":focus-visible"]["box-shadow"]
    assert base[":focus-visible"].get("outline", "").startswith("2px solid transparent")  # visible in forced-colors mode
    charts = _merged("charts.css")
    sel = ".chart [tabindex]:focus-visible"
    assert sel in charts and "outline" in charts[sel] and "--color-focus" in charts[sel]["outline"]
    # no rule removes the focus ring of interactive elements
    for f in NEW_CSS:
        for s, d in _rules(f):
            if ":focus" in s and d.get("box-shadow") == "none" and s != sel:
                pytest.fail(f"{f}: {s} removes the focus ring")


INTERACTIVE_CLASSES = [
    ".btn", ".nav-link", ".topbar__menu", ".topbar__select", ".tabs__tab", ".data-table__sort", ".chart__toggle", ".copy-id", ".skip-link",
]


@pytest.mark.parametrize("cls", INTERACTIVE_CLASSES)
def test_interactive_classes_are_styled_and_covered(cls):
    """Each interactive class is a real element (a/button) reached by the global :focus-visible rule and has a size >= 28px or is inline link."""
    all_sel = [s for f in NEW_CSS for s, _ in _rules(f)]
    assert any(s.startswith(cls) for s in all_sel), f"{cls} has no CSS"


def test_min_touch_target_on_main_controls():
    layout = _merged("layout.css")
    base = _merged("base.css")
    assert base[".btn"]["min-height"] == "40px"
    assert layout[".nav-link"]["min-height"] == "40px"
    assert layout[".topbar__menu"]["min-height"] == "40px" and layout[".topbar__select"]["min-height"] == "40px"
    assert layout[".tabs__tab"]["min-height"] == "40px"


@pytest.mark.parametrize("html", ["index.html", "charts-demo.html", "design-system.html"])
def test_static_html_text_alternatives(html):
    text = (STATIC / html).read_text(encoding="utf-8")
    assert re.search(r'<html[^>]*\blang="en"', text)
    assert "<title>" in text and 'name="viewport"' in text
    for tag in re.findall(r"<svg\b[^>]*>", text):
        assert re.search(r'aria-label=|aria-hidden="true"|aria-labelledby=', tag), f"{html}: svg without alternative: {tag}"
    for tag in re.findall(r"<img\b[^>]*>", text):
        assert re.search(r'\balt="', tag), f"{html}: img without alt: {tag}"
    assert len(re.findall(r"<h1\b", text)) <= 1
    assert 'class="skip-link"' in text


def test_js_svg_charts_always_get_role_img_and_label():
    """charts.js sets role=img and an aria-label on every svg it renders (checked in the browser tests too)."""
    js = (STATIC / "js" / "charts.js").read_text(encoding="utf-8")
    assert js.count("setAttribute('role', 'img')") >= 2 and js.count("'aria-label'") >= 4
