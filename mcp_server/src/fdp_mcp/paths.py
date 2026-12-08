"""Path resolution into tool results, shared by the golden-question runner and the report checker.

Syntax: `a.b` (keys), `a[0]` / `a[-1]` (index), `a[key=value,k2.sub=v2]` (first list item whose keys equal the
values), `a[*].b` (list of b over every item; a `[*]` makes the rest of the path map over the list).
"""
from __future__ import annotations

import re

_STEP = re.compile(r"\[[^\]]*\]|[^.\[\]]+")


class PathError(LookupError):
    """The path does not resolve in the result."""


def _dig(item, dotted: str):
    for part in dotted.split("."):
        item = item[part] if isinstance(item, dict) else None
        if item is None:
            return None
    return item


def _select(items, sel: str):
    """`0`, `-1` (index), `*` (every item), or `key=value[,key2.sub=value2]` (first item matching all conditions)."""
    if sel == "*":
        return list(items)
    if "=" in sel:
        conds = [c.split("=", 1) for c in sel.split(",")]
        try:
            return next(i for i in items if all(str(_dig(i, k)) == v for k, v in conds))
        except StopIteration:
            raise PathError(f"no list item matches [{sel}]") from None
    try:
        return items[int(sel)]
    except (IndexError, ValueError, TypeError) as exc:
        raise PathError(f"bad index [{sel}]: {exc}") from None


def get_path(obj, path: str):
    steps = _STEP.findall(path)
    for pos, step in enumerate(steps):
        if step.startswith("["):
            sel = step[1:-1]
            if sel == "*":
                rest = "".join(s if s.startswith("[") else "." + s for s in steps[pos + 1:]).lstrip(".")
                return [get_path(i, rest) if rest else i for i in obj]
            obj = _select(obj, sel)
        else:
            try:
                obj = obj[step]
            except (KeyError, TypeError) as exc:
                raise PathError(f"key {step!r} not found ({exc.__class__.__name__})") from None
    return obj
