"""Review desk: agent-written reports (docs/reports/*.md), their pre-check, and the human review action."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fdp_mcp import reports as rep
from pydantic import BaseModel, Field

from .. import common

router = APIRouter(tags=["reports"])
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
TRIPWIRE = ("The review control is a tripwire, not a security boundary: it makes an unreviewed report visibly unreviewed and "
            "records who reviewed it and a content hash, but anyone with file access can edit the Markdown or the front matter. "
            "Publishing needs a passing pre-check with the evidence re-run.")
REVIEW_NOTE = ("Marking a report as reviewed is a visible check, not a security control: anyone with access to the files "
               "can still edit a report.")


def find_report(name: str) -> Path:
    if not NAME_RE.match(name or ""):
        raise common.ApiError(400, "invalid_input", "A report is addressed by its file name, e.g. 2026-12-07-data-health-2020-09-22.md.")
    files = {p.name: p for p in rep.report_files()}
    hit = files.get(name) or files.get(name + ".md")
    if hit is None:
        raise common.ApiError(404, "unknown_report", f"No report named {name!r}.", "List them with GET /api/reports.")
    return hit


def _precheck(res: Any) -> dict[str, Any]:
    return {"ok": res.ok, "errors": res.errors, "warnings": res.warnings, "evidence_checked": res.evidence_checked,
            "reran": res.reran, "summary": res.summary()}


def _detail(path: Path) -> dict[str, Any]:
    try:
        parsed = rep.parse_report(path)
    except rep.ReportError as exc:
        raise common.ApiError(400, "unreadable_report", f"{path.name} is not a readable report: {exc}") from exc
    pre = rep.precheck(path, rerun=True)
    meta = dict(parsed.meta)
    evidence = meta.pop("evidence", [])
    return {"file": path.name, "front_matter": meta, "evidence": evidence, "body": parsed.body,
            "precheck": _precheck(pre), "review_enabled": common.portal_settings().allow_review}


@router.get("/reports")
def reports_list():
    rows = rep.list_reports(rerun=False)
    return common.envelope({"reports": rows, "review_enabled": common.portal_settings().allow_review},
                           ["The checks shown here were not re-run; open a report to re-run them.", REVIEW_NOTE])


@router.get("/reports/{name}")
def report_detail(name: str):
    return common.envelope(_detail(find_report(name)), ["The checks were re-run just now against the data.", REVIEW_NOTE])


class ReviewBody(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)


@router.post("/reports/{name}/review")
def review(name: str, body: ReviewBody):
    settings = common.portal_settings()
    if not settings.allow_review:
        raise common.ApiError(403, "review_disabled", "Review actions are switched off on this portal.",
                              "Set FDP_PORTAL_ALLOW_REVIEW=1 and restart to let a human move a report "
                              "draft -> reviewed -> published. " + TRIPWIRE)
    path = find_report(name)
    try:
        cur = rep.parse_report(path).meta.get("status")
        nxt = rep.TRANSITIONS.get(cur)
        if nxt is None:
            raise common.ApiError(400, "no_transition", f"The report is {cur!r}: there is no next status.")
        res = rep.set_status(path, nxt, body.reviewer)
    except rep.ReportError as exc:
        raise common.ApiError(400, "review_refused", str(exc)) from exc
    return common.envelope({"file": path.name, "previous_status": cur, "status": nxt, "reviewer": body.reviewer.strip(),
                            "precheck": _precheck(res)}, [REVIEW_NOTE])
