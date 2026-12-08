"""People-facing wording for alerts shown in the portal.

The MCP tool `list_alerts` writes `cause` and `action` for an AI agent (tool calls such as
`analyze_rca(...)`, `dimension=value` pairs, rule codes). The portal rewrites those two fields, and the
A1 title, from the structured `evidence`, so a reader sees plain sentences. The tool output is unchanged.
"""
from __future__ import annotations

from typing import Any

from fdp_mcp import tools

FREEZE_NOTE = "The data is a fixed snapshot, so its freshness does not change."
CHANNEL_NOTE = "Store and online are read from a channel code that is assumed, not confirmed."


def _labels() -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], str]]:
    """(domain, metric id) -> metric label and (domain, dimension id) -> dimension label."""
    ctx = tools.get_context()
    metrics, dims = {}, {}
    for spec in ctx.registry.specs.values():
        for mid, m in spec.metrics.items():
            metrics[(spec.domain, mid)] = m.label or mid.replace("_", " ")
        for did, d in spec.dimensions.items():
            dims[(spec.domain, did)] = (d.label or did.replace("_", " ")).lower()
    return metrics, dims


def _drivers(ev: dict[str, Any], domain: str, dims: dict[tuple[str, str], str]) -> str:
    parts = []
    for d in (ev.get("top_drivers") or [])[:3]:
        name = dims.get((domain, d.get("dimension", "")), str(d.get("dimension", "")).replace("_", " "))
        pct = d.get("explains_pct")
        share = f", {pct:.0f}%" if isinstance(pct, (int, float)) else ""
        parts.append(f"{d.get('value')} ({name}{share})")
    text = "; ".join(parts)
    if any(isinstance(d.get("explains_pct"), (int, float)) and d["explains_pct"] > 100
           for d in (ev.get("top_drivers") or [])[:3]):
        text += " (over 100% means other segments moved the other way)"
    return text


def for_people(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copies of the alerts with plain `title` (A1), `cause` and `action`."""
    metrics, dims = _labels()
    out = []
    for a in alerts:
        a = dict(a)
        ev = a.get("evidence") or {}
        rule = a.get("rule")
        domain = ev.get("domain", "sales")
        label = metrics.get((domain, ev.get("metric", "")), ev.get("metric", "this metric"))
        periods = f"{ev.get('prev_period')} to {ev.get('period')}" if ev.get("period") else ""
        drivers = _drivers(ev, domain, dims)
        if rule == "A1":
            a["title"] = f"{str(ev.get('source', 'source')).capitalize()} data runs to {ev.get('latest_at')}"
            a["cause"] = FREEZE_NOTE
            a["action"] = "No action needed."
        elif rule == "A5":
            a["cause"] = (f"Most of the drop sits in {drivers}." if drivers
                          else "No single segment explains the drop.")
            a["action"] = f"Open the question board for {label.lower()}, {periods}, and check the top segment."
        elif rule == "A9":
            a["cause"] = (f"The segments that moved the share most: {drivers}. {CHANNEL_NOTE}" if drivers
                          else CHANNEL_NOTE)
            a["action"] = (f"Open the question board for {label.lower()}, {periods}: a share can rise because "
                           "the other channel shrank, so check both channels before acting.")
        elif rule == "A8":
            a["cause"] = "The day is far from the recent daily pattern; a one-day outlier, not a trend."
            a["action"] = "Check the day in Trends before acting."
        elif rule == "A10":
            a["cause"] = ("The blended recommender scored below the popularity baseline in the latest "
                          "offline evaluation.")
            a["action"] = "Open Recommendations and look at the weakest segments."
        elif rule == "A2":
            a["action"] = "Open Platform to see which data checks failed."
        out.append(a)
    return out
