"""Shared pieces of the portal API: settings, the common response envelope, errors, id handling.

Rules enforced here (docs/design.md section 12, apps/portal/AGENTS.md):
- every JSON answer is `{"data": ..., "meta": {...}}` or `{"error": {"code", "message", "hint"}}`;
- a full 64-hex customer id never leaves the server (`scrub` shortens any such string to 8 characters);
- customer ids come in as the 8-character prefix and are resolved server-side (`resolve_customer`);
- the warehouse is read-only; request text is never SQL (identifiers are fixed in code, values are bound).
"""
from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.encoders import jsonable_encoder
from fdp_mcp import tools
from fdp_mcp.db import DatabaseError
from fdp_mcp.registry import load_dbt_vars

from . import caveats as cav

API_VERSION = "1"
SALES = "sales"
_TRUE = {"1", "true", "yes", "on"}
LONG_ID = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{64}(?![0-9A-Za-z])")
PREFIX_RE = re.compile(r"^[0-9a-f]{8}$")
IDENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
LABEL_RE = re.compile(r"^[A-Za-z0-9 _.:()+<>=/-]{1,80}$")
SHORT_ID_LEN = 8


class ApiError(Exception):
    """An error the API reports as `{"error": {code, message, hint}}` with `status`."""

    def __init__(self, status: int, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.status, self.code, self.message, self.hint = status, code, message, hint


# ------------------------------------------------------------------------------------------ settings
@dataclass(frozen=True)
class PortalSettings:
    allow_review: bool
    static_dir: Path
    events_file: Path
    log_level: str


def portal_settings() -> PortalSettings:
    """Read on every call (cheap) so tests and operators can change the environment."""
    here = Path(__file__).resolve().parent
    static = (os.environ.get("FDP_PORTAL_STATIC_DIR") or "").strip()
    events = (os.environ.get("FDP_PORTAL_EVENTS_FILE") or "").strip()
    return PortalSettings(
        allow_review=(os.environ.get("FDP_PORTAL_ALLOW_REVIEW") or "").strip().lower() in _TRUE,
        static_dir=Path(static) if static else here / "static",
        events_file=Path(events) if events else here / "events.yml",
        log_level=(os.environ.get("FDP_PORTAL_LOG_LEVEL") or "INFO").strip().upper(),
    )


# ------------------------------------------------------------------------------------------ context
def ctx() -> tools.Context:
    """The shared fdp_mcp context (registry, read-only DuckDB, manifest). Tests monkeypatch this function."""
    try:
        return tools.get_context()
    except RuntimeError as exc:                      # repo root not found
        raise ApiError(503, "not_configured", str(exc), "Run the portal from inside the repository.") from exc


def repo_root() -> Path:
    return ctx().settings.repo_root


def sales_spec(c: tools.Context | None = None):
    return (c or ctx()).spec(SALES)


@functools.lru_cache(maxsize=4)
def _as_of_from(path: str, mtime: float) -> str | None:
    try:
        v = load_dbt_vars(Path(path)).get("as_of_date")
    except Exception:                                # noqa: BLE001 - optional information
        return None
    return str(v) if v is not None else None


def as_of_date(c: tools.Context | None = None) -> str | None:
    """The frozen clock: dbt var `as_of_date` (BR06), else the data_through of the sales marts."""
    c = c or ctx()
    p = c.settings.dbt_project_path
    got = _as_of_from(str(p), p.stat().st_mtime if p.is_file() else 0.0)
    return got or data_through(c)


def data_through(c: tools.Context | None = None) -> str | None:
    c = c or ctx()
    try:
        return c.data_through(c.spec(SALES))
    except (DatabaseError, Exception):               # noqa: BLE001 - meta must never break an answer
        return None


def base_meta(c: tools.Context | None = None) -> dict[str, Any]:
    try:
        c = c or ctx()
        through = data_through(c)
        return {"data_through": through, "as_of_date": as_of_date(c) or through, "target": c.settings.target,
                "synthetic": c.settings.target == "sample", "caveats": []}
    except ApiError:
        return {"data_through": None, "as_of_date": None, "target": None, "synthetic": None, "caveats": []}


# ------------------------------------------------------------------------------------------ envelope
def scrub(obj: Any) -> Any:
    """Shorten every 64-hex string (a full customer id) to its first 8 characters, recursively."""
    if isinstance(obj, str):
        return LONG_ID.sub(lambda m: m.group(0)[:SHORT_ID_LEN], obj)
    if isinstance(obj, dict):
        return {(scrub(k) if isinstance(k, str) else k): scrub(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v) for v in obj]
    return obj


# Tool caveats are written for an AI agent ("... State this caveat in the answer."). People reading the
# portal must not see instructions meant for a model, nor the internal verification recipe.
_AGENT_ONLY = re.compile(r"\s*(?:To confirm:.*?)?State this caveat in the answer\.", re.DOTALL)


def for_people(obj: Any) -> Any:
    """Remove agent-only instructions from every string of a response."""
    if isinstance(obj, str):
        return _AGENT_ONLY.sub("", obj).strip() if "State this caveat" in obj else obj
    if isinstance(obj, dict):
        return {k: for_people(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [for_people(v) for v in obj]
    return obj


def envelope(data: Any, caveats: list[str] | tuple[str, ...] = (), *, audience: str = "people",
             **meta_extra: Any) -> dict[str, Any]:
    """The one response envelope. Every caveat and every data note field goes through `caveats` (plain sentences
    for people, at most 4, most important first). `audience="ask"` (the Ask AI answer only) keeps AI wording."""
    allow_ai = audience == "ask"
    meta = base_meta()
    meta.update(meta_extra)
    body = for_people(scrub(jsonable_encoder({"data": data, "meta": meta})))
    body["meta"]["caveats"] = cav.people_caveats(scrub(list(caveats)), allow_ai=allow_ai)
    body["data"] = cav.people_data(body["data"], allow_ai=allow_ai)
    return body


def error_body(code: str, message: str, hint: str = "") -> dict[str, Any]:
    return scrub({"error": {"code": code, "message": message, "hint": hint}})


def short_id(cid: str) -> str:
    return cid[:SHORT_ID_LEN]


# ------------------------------------------------------------------------------------------ validation
def check_ident(value: str | None, what: str, *, required: bool = False) -> str | None:
    """Identifiers (metric, dimension, domain, tree ids) are letters, digits and underscore only."""
    if value is None or value == "":
        if required:
            raise ApiError(400, "invalid_input", f"{what} is required.")
        return None
    if not IDENT_RE.match(value):
        raise ApiError(400, "invalid_input", f"{what} must be a plain identifier (letters, digits, underscore), got {value[:40]!r}.")
    return value


def check_label(value: str | None, what: str) -> str | None:
    if value is None or value == "":
        return None
    if not LABEL_RE.match(value):
        raise ApiError(400, "invalid_input", f"{what} has characters that are not allowed: {value[:40]!r}.")
    return value


def check_date(value: str | None, what: str):
    import datetime as dt

    if value is None or value == "":
        raise ApiError(400, "invalid_input", f"{what} is required (YYYY-MM-DD).")
    try:
        return dt.date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ApiError(400, "invalid_input", f"{what} must be an ISO date YYYY-MM-DD, got {value[:20]!r}.") from exc


def resolve_customer(prefix: str) -> str:
    """8-character prefix -> full customer id (server side only). Unknown -> 404, ambiguous -> 400."""
    p = (prefix or "").strip().lower()
    if not PREFIX_RE.match(p):
        raise ApiError(400, "invalid_input", "A customer is addressed by the first 8 hex characters of its id.",
                       "Take the short id from GET /api/reco/customers.")
    rows = ctx().db.query("SELECT customer_id FROM gold.dim_customer WHERE starts_with(customer_id, ?) "
                          "ORDER BY customer_id LIMIT 3", [p], max_rows=3).rows
    if not rows:
        raise ApiError(404, "unknown_customer", f"No customer starts with {p!r}.", "Take the short id from GET /api/reco/customers.")
    if len(rows) > 1:
        raise ApiError(400, "ambiguous_customer", f"More than one customer starts with {p!r}.",
                       "Pick another customer: the portal addresses customers by an 8-character prefix only.")
    return rows[0][0]


def notes_of(result: dict[str, Any], *extra_keys: str) -> list[str]:
    out = list(result.get("notes") or [])
    for k in extra_keys:
        out += list(result.get(k) or [])
    return out


def compact_row(r: dict[str, Any]) -> dict[str, Any]:
    """A query_metrics data row without the columns every row repeats."""
    out = {"period": r.get("period"), "period_start": r.get("period_start"), "period_end": r.get("period_end"),
           "is_partial": r.get("is_partial"), "value": r.get("value"), "metrics": r.get("metrics")}
    if r.get("keys"):
        out["keys"] = r["keys"]
    if r.get("display"):
        out["display"] = r["display"]
    return out


def complete_periods(domain: str, period_type: str) -> list[dict[str, Any]]:
    """Complete (not partial) periods of a domain, oldest first (via the list_periods tool)."""
    rows = tools.list_periods(domain, period_type)["data"]
    return [p for p in rows if not p["is_partial"]]
