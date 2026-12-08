"""apps/portal/API.md and the application routes agree; the OpenAPI schema is generated; examples are aggregates only."""
from __future__ import annotations

import json
import re
from pathlib import Path

from apps.portal.main import create_app

DOC = Path(__file__).resolve().parents[2] / "apps" / "portal" / "API.md"
HEADING = re.compile(r"^### (GET|POST|PUT|PATCH|DELETE) (/api/\S+)\s*$", re.MULTILINE)


def documented() -> set[tuple[str, str]]:
    return {(m, p) for m, p in HEADING.findall(DOC.read_text(encoding="utf-8"))}


def routes() -> set[tuple[str, str]]:
    schema = create_app().openapi()
    return {(m.upper(), path) for path, item in schema["paths"].items() for m in item}


def test_every_documented_endpoint_exists_and_every_route_is_documented():
    doc, live = documented(), routes()
    assert doc - live == set(), f"documented but not implemented: {sorted(doc - live)}"
    assert live - doc == set(), f"implemented but not documented: {sorted(live - doc)}"
    assert len(live) == 25


def test_openapi_schema_is_generated_and_cors_is_off():
    app = create_app()
    schema = app.openapi()
    assert schema["info"]["title"] == "fdp portal API" and schema["openapi"].startswith("3.")
    assert not any("CORS" in type(m.cls).__name__ if hasattr(m, "cls") else False for m in app.user_middleware)
    assert not any(getattr(m.cls, "__name__", "") == "CORSMiddleware" for m in app.user_middleware)


def test_examples_are_valid_json_envelopes_without_full_ids():
    text = DOC.read_text(encoding="utf-8")
    assert not re.search(r"[0-9a-fA-F]{64}", text), "API.md must not contain a full 64-hex id"
    blocks = re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)
    assert len(blocks) >= 25
    for b in blocks:
        obj = json.loads(b)
        assert "meta" in obj or "error" in obj, b[:80]


def test_each_endpoint_section_has_an_example():
    text = DOC.read_text(encoding="utf-8")
    for m in HEADING.finditer(text):
        nxt = HEADING.search(text, m.end())
        section = text[m.end(): nxt.start() if nxt else len(text)]
        assert "```json" in section, f"{m.group(0)} has no example response"
