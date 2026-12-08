"""POST /api/ask: optional Ask AI (404 unless ANTHROPIC_API_KEY and the `anthropic` package are present)."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import ask_ai, common

router = APIRouter(tags=["ask"])


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=ask_ai.MAX_QUESTION_CHARS)


@router.post("/ask")
def ask(body: AskBody):
    st = ask_ai.ask_status()
    if not st["configured"]:
        raise common.ApiError(404, "ask_not_configured", "Ask AI is not configured on this portal.",
                              "Set ANTHROPIC_API_KEY and run `uv sync --extra ask` (optional feature).")
    try:
        out = ask_ai.ask(body.question)
    except ask_ai.AskNotConfigured as exc:
        raise common.ApiError(404, "ask_not_configured", str(exc), "Set ANTHROPIC_API_KEY (optional feature).") from exc
    except ask_ai.AskLimitReached as exc:
        raise common.ApiError(429, "ask_limit_reached", str(exc), "The daily limit is FDP_ASK_DAILY_LIMIT.") from exc
    except ValueError as exc:
        raise common.ApiError(400, "invalid_input", str(exc)) from exc
    data = {"answer": out["answer"], "tools_called": [{"name": t["name"], "args": t.get("args"), "error": t.get("error")}
                                                      for t in out["tools_called"]],
            "steps": out["steps"], "model": out["model"], "stopped": out["stopped"], "truncated": out["truncated"],
            "usage": out["usage"], "latency_s": out["latency_s"], "status": ask_ai.ask_status()}
    return common.envelope(data, ["The answer was written by an AI model from certified tool results; check the tools called."],
                           audience="ask")
