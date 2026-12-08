"""Protocol check: the analysis skills are served as MCP prompts over stdio (docs/design.md 13.3)."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SKILLS = sorted(p.parent.name for p in (ROOT / ".claude" / "skills").glob("analysis-*/SKILL.md"))


@pytest.mark.skipif(not SKILLS, reason="no analysis skills present")
def test_analysis_skills_are_served_as_prompts():
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(command=sys.executable, args=["-m", "fdp_mcp.server"], cwd=str(ROOT),
                                   env={**os.environ})

    async def run():
        async with Client(params) as client:
            listed = await client.list_prompts()
            names = [p.name for p in listed.prompts]
            first = await client.get_prompt(names[0], {"focus": "check the channel split"}) if names else None
            return names, first

    names, first = asyncio.run(asyncio.wait_for(run(), 120))
    assert sorted(names) == sorted(s.replace("-", "_") for s in SKILLS)
    text = "".join(getattr(m.content, "text", "") for m in first.messages)
    assert "check the channel split" in text and "## Steps" in text   # inputs filled in, skill body included
