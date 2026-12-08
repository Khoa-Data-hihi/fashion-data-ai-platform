"""Playwright fixtures for the portal UI tests.

Stage 1 serves ``apps/portal/static`` with a tiny stdlib static server; a later stage switches ``static_server`` to the
real FastAPI app. If Playwright or its Chromium build is missing, every UI test is skipped with a clear reason
(never faked as passing): ``uv run playwright install chromium``.
"""
from __future__ import annotations

import functools
import http.server
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "apps" / "portal" / "static"
SCREENSHOTS = ROOT / "var" / "screenshots"

SKIP_HINT = "Playwright/Chromium is not available: run `uv sync --extra ui` then `uv run playwright install chromium`"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def static_server() -> Iterator[str]:
    """Base URL (``http://127.0.0.1:<port>/``) of the static portal files."""
    handler = functools.partial(_QuietHandler, directory=str(STATIC))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def live_server() -> Iterator[str]:
    """Base URL of the REAL portal (FastAPI + static files) on the sample warehouse, read-only.

    Starts ``uvicorn apps.portal.main:app`` as a subprocess. Review actions stay disabled and Ask AI hidden
    (no API key) so UI tests see the default demo configuration. Skips when the warehouse does not exist.
    """
    target = os.environ.get("FDP_TARGET", "sample")
    db = ROOT / "warehouse" / "db" / ("fdp.duckdb" if target == "full" else "fdp_sample.duckdb")
    if not db.exists() and "FDP_DUCKDB_PATH" not in os.environ:
        pytest.skip(f"warehouse not built ({db.name}); run the dbt build first")
    port = _free_port()
    env = {**os.environ, "FDP_TARGET": target, "FDP_PORTAL_ALLOW_REVIEW": "0"}
    env.pop("ANTHROPIC_API_KEY", None)
    # Server output goes to a file, never to an unread pipe: a full pipe buffer would block the server.
    log_path = ROOT / "var" / f"ui-test-server-{port}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "apps.portal.main:app", "--host", "127.0.0.1", "--port", str(port),
         "--log-level", "warning"],
        cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}/"
    try:
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                err = log_path.read_text(encoding="utf-8", errors="replace")[-800:]
                pytest.fail("portal server exited early: " + " | ".join(err.splitlines()))
            try:
                with urllib.request.urlopen(base + "api/status", timeout=3) as r:
                    if r.status == 200:
                        break
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
                time.sleep(0.5)
        else:
            pytest.fail("portal server did not become ready within 90 s")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


@pytest.fixture(scope="session")
def browser() -> Iterator[object]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip(SKIP_HINT)
    pw = sync_playwright().start()
    try:
        try:
            b = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - browser binary missing, sandbox problems, ...
            pytest.skip(f"{SKIP_HINT} ({type(exc).__name__}: {str(exc).splitlines()[0]})")
        yield b
        b.close()
    finally:
        pw.stop()


class Portal:
    """A Playwright page plus collectors for console errors, page errors and failed requests."""

    def __init__(self, page: object, base: str) -> None:
        self.page = page
        self.base = base
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.failed_requests: list[str] = []
        page.on("console", lambda m: self.console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.page_errors.append(str(e)))
        page.on("requestfailed", lambda r: self.failed_requests.append(f"{r.method} {r.url} {r.failure}"))
        page.on(
            "response",
            lambda r: self.failed_requests.append(f"{r.status} {r.url}") if r.status >= 400 else None,
        )

    def goto(self, path: str = "index.html", hash_: str = "", mock: bool = True, wait_ready: bool = True) -> None:
        sep = "&" if "?" in path else "?"
        url = self.base + path + (f"{sep}mock=1" if mock else "") + hash_
        self.page.goto(url)
        if wait_ready:
            self.page.wait_for_selector("html[data-ready='1']")

    def errors(self) -> list[str]:
        return [*self.console_errors, *self.page_errors, *self.failed_requests]

    def assert_clean(self) -> None:
        assert not self.errors(), "browser problems:\n" + "\n".join(self.errors())

    def screenshot(self, name: str, full_page: bool = True) -> Path:
        SCREENSHOTS.mkdir(parents=True, exist_ok=True)
        path = SCREENSHOTS / f"{name}.png"
        self.page.screenshot(path=str(path), full_page=full_page)
        return path


@pytest.fixture()
def portal(browser: object, static_server: str) -> Iterator[Portal]:
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    try:
        yield Portal(page, static_server)
    finally:
        ctx.close()


@pytest.fixture()
def portal_mobile(browser: object, static_server: str) -> Iterator[Portal]:
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2)
    page = ctx.new_page()
    try:
        yield Portal(page, static_server)
    finally:
        ctx.close()


@pytest.fixture()
def live(browser: object, live_server: str) -> Iterator[Portal]:
    """Desktop page on the REAL app (no mock mode). Use ``live.goto('', hash_='#/overview', mock=False)``."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    try:
        yield Portal(page, live_server)
    finally:
        ctx.close()


@pytest.fixture()
def live_mobile(browser: object, live_server: str) -> Iterator[Portal]:
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2)
    page = ctx.new_page()
    try:
        yield Portal(page, live_server)
    finally:
        ctx.close()


@pytest.fixture()
def live_tablet(browser: object, live_server: str) -> Iterator[Portal]:
    """800 px wide: the sidebar is a drawer behind the Menu button."""
    ctx = browser.new_context(viewport={"width": 800, "height": 900})
    page = ctx.new_page()
    try:
        yield Portal(page, live_server)
    finally:
        ctx.close()
