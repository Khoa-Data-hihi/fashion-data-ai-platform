"""Optional data scope: allowed values per dimension, e.g. a user who may only see sales_channel = Store.

Pattern: a ContextVar (demonstration only: enforced in the application, not in the database).
FDP_SCOPE="sales_channel=Store;age_band=25-34,35-44" sets it for a process; `request_scope` sets it per request.
Unset = no restriction. A scope forces filters on the dimension and refuses values outside it. The '(All)' total row of
the period mart contains values outside the scope, so with a scope the period mart is only served as a breakdown of a
scoped dimension (rows filtered to the allowed values); combinations go through the daily mart.
"""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar

from .registry import TOTAL, Spec
from .sql_builders import resolve_dimension

Scope = dict[str, tuple[str, ...]]
_REQUEST: ContextVar[Scope | None] = ContextVar("fdp_scope", default=None)


class ScopeError(ValueError):
    """The request asks for data outside the user's scope."""


def parse_scope(text: str | None) -> Scope:
    scope: Scope = {}
    for part in (text or "").split(";"):
        if "=" in part:
            dim, vals = part.split("=", 1)
            values = tuple(v.strip() for v in vals.split(",") if v.strip())
            if dim.strip() and values:
                scope[dim.strip()] = values
    return scope


def current_scope() -> Scope:
    req = _REQUEST.get()
    return req if req is not None else parse_scope(os.environ.get("FDP_SCOPE"))


@contextmanager
def request_scope(scope: Mapping[str, Sequence[str]] | None) -> Iterator[None]:
    """Tools called inside this block answer for `scope` ({} = no restriction), whatever FDP_SCOPE says."""
    token = _REQUEST.set({k: tuple(v) for k, v in (scope or {}).items()})
    try:
        yield
    finally:
        _REQUEST.reset(token)


def _merge(spec: Spec, dim_id: str, asked: Sequence[str] | None, allowed: Sequence[str]) -> list[str]:
    allow_l = {a.lower(): a for a in allowed}
    if not asked:
        return list(allowed)
    bad = [v for v in asked if v.lower() not in allow_l]
    if bad:
        raise ScopeError(f"Access denied: values {bad} of {dim_id!r} are outside your scope {list(allowed)}.")
    return [allow_l[v.lower()] for v in asked]


def _scoped(spec: Spec, scope: Scope) -> dict[str, tuple[str, ...]]:
    return {resolve_dimension(spec, k).id: v for k, v in scope.items()}


def enforce_period(spec: Spec, breakdown: str | None, filters: Mapping[str, Sequence[str] | str] | None,
                   scope: Scope | None = None) -> tuple[str | None, dict[str, list[str]]]:
    """Return (breakdown, filters) with the scope forced on a period-mart request."""
    scoped = _scoped(spec, current_scope() if scope is None else scope)
    flt = {resolve_dimension(spec, k).id: ([v] if isinstance(v, str) else list(v)) for k, v in (filters or {}).items()}
    if not scoped:
        return breakdown, flt
    dim = resolve_dimension(spec, breakdown).id if breakdown and breakdown != TOTAL else None
    if len(scoped) > 1 or dim is None or dim not in scoped:
        raise ScopeError(
            f"Access denied: your scope limits {sorted(scoped)}. The period mart's total row and other breakdowns "
            f"include values outside it. Use breakdown={next(iter(scoped))!r} (only one scoped dimension) or, for "
            "additive metrics, query_daily, which applies the scope as filters.")
    flt[dim] = _merge(spec, dim, flt.get(dim), scoped[dim])
    return breakdown, flt


def enforce_daily(spec: Spec, filters: Mapping[str, Sequence[str] | str] | None,
                  scope: Scope | None = None) -> dict[str, list[str]]:
    """Return the filters with the scope forced on a daily-mart request."""
    scoped = _scoped(spec, current_scope() if scope is None else scope)
    flt = {resolve_dimension(spec, k).id: ([v] if isinstance(v, str) else list(v)) for k, v in (filters or {}).items()}
    for dim, allowed in scoped.items():
        if not spec.dimensions[dim].in_daily_mart:
            raise ScopeError(f"Access denied: scoped dimension {dim!r} is not in the daily mart, so the scope cannot be applied.")
        flt[dim] = _merge(spec, dim, flt.get(dim), allowed)
    return flt
