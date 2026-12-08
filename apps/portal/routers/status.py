"""GET /api/status: what the portal is serving and which optional parts are on."""
from __future__ import annotations

import platform
from collections import Counter
from importlib import metadata

from fastapi import APIRouter

from .. import ask_ai, common

router = APIRouter(tags=["status"])


def _version() -> str:
    try:
        return metadata.version("fashion-data-ai-platform")
    except metadata.PackageNotFoundError:
        return "0.1.0"


@router.get("/status")
def status():
    ask = ask_ai.ask_status()
    warehouse_ok, counts, caveats = True, {"certified": 0, "draft": 0, "deprecated": 0}, []
    by_domain: dict[str, dict[str, int]] = {}
    try:
        c = common.ctx()
        for dom, spec in c.registry.specs.items():
            cnt = Counter(m.status for m in spec.metrics.values())
            by_domain[dom] = {k: cnt.get(k, 0) for k in ("certified", "draft", "deprecated")}
            for k in counts:
                counts[k] += cnt.get(k, 0)
        warehouse_ok = c.settings.duckdb_path.is_file()
        wh_name = c.settings.duckdb_path.name
    except common.ApiError:
        warehouse_ok, wh_name = False, None
    if not warehouse_ok:
        caveats.append("The data warehouse is not built yet, so the data pages cannot load.")
    from fdp_mcp import server

    data = {
        "as_of_date": common.as_of_date() if warehouse_ok else None,
        "data_through": common.data_through() if warehouse_ok else None,
        "target": common.base_meta()["target"],
        "synthetic": common.base_meta()["synthetic"],
        "warehouse": {"available": warehouse_ok, "file": wh_name},
        "tools": {"count": len(server.TOOL_NAMES)},
        "metrics": {**counts, "by_domain": by_domain},
        "ask_ai": ask,
        "review_actions_enabled": common.portal_settings().allow_review,
        "version": {"app": _version(), "api": common.API_VERSION, "python": platform.python_version()},
    }
    return common.envelope(data, caveats)
