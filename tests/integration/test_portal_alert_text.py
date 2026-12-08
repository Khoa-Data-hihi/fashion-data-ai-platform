"""Alerts in the portal read as plain sentences: no tool calls, no dimension=value pairs, no rule codes."""
from __future__ import annotations

import re

import pytest
from fdp_mcp.env import load_settings

pytestmark = pytest.mark.integration
CODE_LIKE = re.compile(r"analyze_rca|query_metrics|\w+=\w|\(\s*metric\s*=|BR\d\d|_[a-z]+_|as_of_date")


@pytest.fixture(scope="module")
def client():
    if not load_settings().duckdb_path.exists():
        pytest.skip("warehouse not built")
    from fastapi.testclient import TestClient

    from apps.portal.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("as_of", [None, "2020-04-05"])
def test_alert_text_is_plain(client, as_of):
    url = "/api/alerts" + (f"?as_of={as_of}" if as_of else "")
    alerts = client.get(url).json()["data"]["alerts"]
    assert alerts, "expected at least one alert"
    for a in alerts:
        for field in ("title", "cause", "action"):
            text = a.get(field) or ""
            assert not CODE_LIKE.search(text), f"{a['id']} {field}: {text}"
            assert len(text) <= 260, f"{a['id']} {field} too long"


def test_drop_alert_names_the_segments(client):
    alerts = client.get("/api/alerts?as_of=2020-04-05").json()["data"]["alerts"]
    drop = next(a for a in alerts if a["rule"] == "A5")
    assert "Store (channel" in drop["cause"]
    assert drop["action"].startswith("Open the question board")
