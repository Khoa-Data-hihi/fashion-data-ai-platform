"""The shell works against the REAL portal (FastAPI + sample warehouse), not only the static mock."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.ui


def test_shell_loads_on_the_real_app(live):
    live.goto("", hash_="#/overview", mock=False)
    assert live.page.locator("nav a").count() >= 10          # tabs rendered from the real /api/status
    assert "Ask AI" not in live.page.locator("nav").inner_text()   # hidden without an API key
    assert "synthetic" in live.page.content().lower()        # the banner comes from the API meta
    live.assert_clean()
