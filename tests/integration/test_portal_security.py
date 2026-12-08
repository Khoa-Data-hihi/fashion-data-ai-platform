"""Hostile requests against the portal: path traversal, injection-like input, review gate, id leakage."""
from __future__ import annotations

import re

import pytest
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration

LONG_HEX = re.compile(r"[0-9a-fA-F]{64}")


@pytest.fixture(scope="module")
def client():
    if not load_settings().duckdb_path.exists():
        pytest.skip("warehouse not built")
    from fastapi.testclient import TestClient

    from apps.portal.main import app

    with TestClient(app) as test_client:
        yield test_client


TRAVERSAL = ["..%2F..%2FAGENTS.md", "..%5C..%5CAGENTS.md", "%2e%2e%2f%2e%2e%2f.env", "README.md",
             "C:%5CWindows%5Cwin.ini"]


@pytest.mark.parametrize("name", TRAVERSAL)
def test_report_names_cannot_leave_the_reports_folder(client, name):
    res = client.get(f"/api/reports/{name}")
    assert res.status_code in (400, 404), res.text[:200]
    assert "Hard rules" not in res.text and "[fonts]" not in res.text


@pytest.mark.parametrize("path", ["/../AGENTS.md", "/%2e%2e/%2e%2e/AGENTS.md", "/..%2fcommon.py", "/%2e%2e%5ccommon.py"])
def test_static_mount_serves_only_static_files(client, path):
    res = client.get(path)
    assert "Hard rules" not in res.text and "def envelope" not in res.text


def test_review_is_refused_by_default(client, monkeypatch):
    monkeypatch.delenv("FDP_PORTAL_ALLOW_REVIEW", raising=False)
    name = client.get("/api/reports").json()["data"]["reports"][0]["file"]
    res = client.post(f"/api/reports/{name}/review", json={"reviewer": "Somebody Human"})
    assert res.status_code == 403
    assert client.get(f"/api/reports/{name}").json()["data"]["front_matter"]["status"] == "draft"


@pytest.mark.parametrize("url", [
    "/api/products/similar/1' OR '1'='1",
    "/api/products/search?q=x&index_group=Sport' OR 1=1 --",
    "/api/trends?domain=sales&metric=sales;drop table x&grain=week",
    "/api/reco/customer/%25%25%25%25%25%25%25%25",
    "/api/reco/customer/' OR 1=1",
    "/api/alerts?as_of=2020-04-05' OR '1'='1",
])
def test_injection_like_input_is_refused(client, url):
    res = client.get(url)
    assert res.status_code in (400, 404, 422), f"{res.status_code} {res.text[:200]}"


def test_unknown_customer_prefix_does_not_guess(client):
    res = client.get("/api/reco/customer/00000000")
    assert res.status_code in (404, 400)


def test_no_endpoint_returns_a_full_customer_id(client):
    customers = client.get("/api/reco/customers").json()["data"]
    items = customers["customers"] if isinstance(customers, dict) else customers
    short = items[0].get("short_id") or items[0].get("id") or items[0].get("customer")
    for url in ["/api/reco/customers", f"/api/reco/customer/{short}", "/api/platform", "/api/reports", "/api/alerts"]:
        res = client.get(url)
        assert not LONG_HEX.search(res.text), url
