"""Portal backend: FastAPI app. `uv run uvicorn apps.portal.main:app` serves the JSON API under `/api/...` and the
static front end (`apps/portal/static/`) at `/`. No login, CORS off, read-only warehouse. See API.md.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fdp_mcp.db import DatabaseError
from fdp_mcp.registry import SpecError
from fdp_mcp.scope import ScopeError
from fdp_mcp.tools import FdpError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import common
from .routers import ROUTERS

log = logging.getLogger("fdp.portal")

DB_HINT = ("Build the sample warehouse with `uv run dbt build --project-dir warehouse/dbt --target sample` (and "
           "`uv run python -m reco.baselines` for recommendations), or set FDP_DUCKDB_PATH.")
INDEX_HINT = "Build the search indexes with `uv run python -m rag.build_index`."
# FdpError messages that mean "that thing does not exist" rather than "that request is invalid"
NOT_FOUND_MARKERS = ("is not in the product catalogue", "Unknown question tree", "No serving run found")
UNAVAILABLE_MARKERS = ("DuckDB file not found", "reco tables could not be read", "has not been built",
                       "warehouse/dbt/target/manifest.json")


def _json(status: int, code: str, message: str, hint: str = "") -> JSONResponse:
    return JSONResponse(common.error_body(code, message, hint), status_code=status)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logging.getLogger("fdp.portal").setLevel(common.portal_settings().log_level)
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


def _warm_up() -> None:
    """Load the product index and the embedding model once, so the first search is not slow. Failures are ignored."""
    try:
        from fdp_mcp import search

        search.search_articles("dress", None, 1)
    except Exception as exc:                            # noqa: BLE001 - optional; the endpoint reports its own errors
        log.debug("search warm-up skipped: %s", type(exc).__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="fdp portal API", version=common.API_VERSION, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan)
    # CORS is deliberately NOT enabled: the front end is served from the same origin.

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", None) or ("/static" if not request.url.path.startswith("/api") else "/api/?")
            if path.startswith("/") and path != "/" and not path.startswith(("/api", "/static")):
                path = "/api" + path
            # route template only: no query string and no customer-id prefix ever reaches the log
            log.info("%s %s -> %s in %.0f ms", request.method, path, status, (time.perf_counter() - t0) * 1000)

    @app.exception_handler(common.ApiError)
    async def _api_error(_r: Request, exc: common.ApiError):
        return _json(exc.status, exc.code, exc.message, exc.hint)

    @app.exception_handler(FdpError)
    async def _fdp_error(_r: Request, exc: FdpError):
        msg = str(exc)
        if any(m in msg for m in UNAVAILABLE_MARKERS):
            return _json(503, "unavailable", msg, DB_HINT if "DuckDB" in msg or "reco" in msg else INDEX_HINT)
        if any(m in msg for m in NOT_FOUND_MARKERS):
            return _json(404, "not_found", msg, "Check the identifier or list the valid ones first.")
        return _json(400, "refused", msg, "The message lists the valid options; adjust the parameters and retry.")

    @app.exception_handler(ScopeError)
    async def _scope_error(_r: Request, exc: ScopeError):
        return _json(403, "scope_denied", str(exc))

    @app.exception_handler(SpecError)
    async def _spec_error(_r: Request, exc: SpecError):
        return _json(503, "semantic_layer_invalid", str(exc), "Run `uv run python -m fdp_mcp.server --check`.")

    @app.exception_handler(DatabaseError)
    async def _db_error(_r: Request, exc: DatabaseError):
        msg = str(exc)
        if "not found" in msg:
            return _json(503, "warehouse_missing", msg, DB_HINT)
        log.error("database error: %s", msg[:300])
        return _json(500, "database_error", "The query failed.", "See the server log; the warehouse is read-only.")

    @app.exception_handler(RequestValidationError)
    async def _validation(_r: Request, exc: RequestValidationError):
        parts = [f"{'.'.join(str(x) for x in e.get('loc', ())[1:])}: {e.get('msg', 'invalid')}" for e in exc.errors()[:5]]
        return _json(400, "invalid_input", "; ".join(parts) or "Invalid request.", "See apps/portal/API.md for the parameters.")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_r: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _json(exc.status_code, code, str(exc.detail) if exc.status_code != 404 else "Not found.",
                     "See apps/portal/API.md for the endpoints.")

    @app.exception_handler(Exception)
    async def _unexpected(_r: Request, exc: Exception):
        log.exception("unhandled %s", type(exc).__name__)
        return _json(500, "internal_error", "Unexpected server error.", "See the server log.")

    for router in ROUTERS:
        app.include_router(router, prefix="/api")

    static = common.portal_settings().static_dir

    @app.get("/", include_in_schema=False)
    def index():
        page = static / "index.html"
        if page.is_file():
            return FileResponse(page, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"data": {"message": "The front end is not built yet (apps/portal/static/index.html is missing). "
                                      "The API is under /api, docs at /api/docs."}, "meta": common.base_meta()})

    app.mount("/", StaticFiles(directory=static, html=True, check_dir=False), name="static")     # mounted last
    return app


app = create_app()
