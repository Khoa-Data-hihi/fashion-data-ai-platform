"""Every portal GET endpoint (read-only sample warehouse): the caveats and data notes people read are plain sentences.

Each `meta.caveats` item and each data note field (`note`, `notes`, `caveat`, `caveats`; chart annotations excluded)
has no backticks, no `()`, no `=`, no MCP tool name, no agent instruction, no AI wording, is at most 220 characters
and in sentence case. The report list carries no agent / Claude / model wording either.
"""
from __future__ import annotations

import logging
import re

import pytest
from fastapi.testclient import TestClient
from fdp_mcp import server, tools
from fdp_mcp.env import find_repo_root

from apps.portal import caveats as cav
from apps.portal.main import create_app

pytestmark = pytest.mark.integration
ROOT = find_repo_root()


def _get_endpoints() -> list[str]:
    """GET_ENDPOINTS of the portal integration test (tests/unit has a module of the same name, so load it by path)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("_portal_api_integration", ROOT / "tests" / "integration" / "test_portal_api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return list(mod.GET_ENDPOINTS)


GET_ENDPOINTS = _get_endpoints()
AI_WORDS = re.compile(r"\b(agents?|claude|llm|models?)\b", re.IGNORECASE)
SHOUT = re.compile(r"\b[A-Z]{5,}\b")


@pytest.fixture(scope="module")
def client():
    if not (ROOT / "warehouse" / "db" / "fdp_sample.duckdb").is_file():
        pytest.skip("the sample warehouse is not built")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    tools.set_context(None)
    return TestClient(create_app())


@pytest.fixture(scope="module")
def urls(client):
    sample = client.get("/api/reco/customers").json()["data"]["customers"]
    reports = client.get("/api/reports").json()["data"]["reports"]
    return [*GET_ENDPOINTS, "/api/products/filters", f"/api/reco/customer/{sample[0]['customer']}",
            *[f"/api/reports/{r['file']}" for r in reports]]


def people_notes(obj, path=""):
    """(path, text) of every note field a person reads in `data`."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in cav.SKIP_KEYS:
                continue
            if k in cav.NOTE_KEYS:
                for s in v if isinstance(v, list) else [v]:
                    if isinstance(s, str):
                        yield f"{path}.{k}", s
            else:
                yield from people_notes(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for v in obj:
            yield from people_notes(v, f"{path}[]")


def problems(text: str) -> list[str]:
    out = []
    for bad in ("`", "()", "=", "State this caveat"):
        if bad in text:
            out.append(f"contains {bad!r}")
    out += [f"names tool {t}" for t in server.TOOL_NAMES if t in text]
    if len(text) > cav.MAX_LEN:
        out.append(f"{len(text)} characters")
    first = next((ch for ch in text if ch.isalpha()), "")
    if not (first.isupper() or text[:1].isdigit()) or not text.rstrip().endswith((".", "!", "?")) or SHOUT.search(text):
        out.append("not sentence case")
    if AI_WORDS.search(text):
        out.append("AI wording")
    return out


def test_every_get_route_is_linted(urls):
    templates = {path for path, item in create_app().openapi()["paths"].items() if "get" in item}
    covered = {re.sub(r"/reco/customer/\w+$", "/reco/customer/{prefix}",
                      re.sub(r"/reports/.+$", "/reports/{name}",
                             re.sub(r"/products/similar/\w+", "/products/similar/{article_id}",
                                    re.sub(r"/catalog/lineage/\w+/\w+", "/catalog/lineage/{domain}/{metric}",
                                           u.split("?")[0])))) for u in urls}
    assert templates - covered == set(), f"GET routes without a caveat lint call: {sorted(templates - covered)}"


def test_caveats_and_data_notes_are_plain_sentences(client, urls):
    found = []
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, url
        body = r.json()
        caveats = body["meta"]["caveats"]
        assert len(caveats) <= cav.MAX_CAVEATS and len(set(caveats)) == len(caveats), url
        for i, text in enumerate(caveats):
            found += [f"{url} meta.caveats[{i}]: {p}: {text[:80]!r}" for p in problems(text)]
        for path, text in people_notes(body["data"]):
            found += [f"{url} data{path}: {p}: {text[:80]!r}" for p in problems(text)]
    assert not found, "\n".join(found)


def test_report_list_has_no_ai_wording(client):
    rows = client.get("/api/reports").json()["data"]["reports"]
    assert rows, "the sample has reports"
    bad = [f"{r['file']}.{k}: {v!r}" for r in rows for k, v in r.items()
           if isinstance(v, str) and AI_WORDS.search(v)]
    assert not bad, "\n".join(bad)


def test_lint_catches_raw_tool_notes():
    """The lint fails on the notes the tools return before the caveat layer (proof that it can fail)."""
    raw = ["Offline quality (MAP@12) per model and segment: query_metrics(['map_at_12'], 'validation_window', breakdown=..., domain='reco').",
           "`score` is a fused rank score, comparable only inside this customer's list.",
           "CAVEAT BR05 (Channel mapping) is ASSUMED, not confirmed. State this caveat in the answer.",
           "frozen: alerts are evaluated as of as_of_date, not today",
           "The answer was written by an AI model from certified tool results; check the tools called."]
    assert all(problems(t) for t in raw)
    assert all(not problems(s) for s in cav.CATALOGUE.values())
