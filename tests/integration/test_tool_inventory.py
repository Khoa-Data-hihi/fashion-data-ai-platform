"""The three sources of "which MCP tools exist" must agree:

1. registered in the server (`python -m fdp_mcp.server --list-tools`, also `server.TOOL_NAMES`);
2. named in the docs/design.md section 8 table with status `implemented`;
3. exercised by at least one golden question (`tool:` of any evals/*/golden_questions.yml).

Needs no warehouse. Any difference is listed by tool name in the failure message.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


def server_tools() -> list[str]:
    p = subprocess.run([sys.executable, "-m", "fdp_mcp.server", "--list-tools"], cwd=ROOT, capture_output=True, text=True,
                       timeout=120, check=True)
    return [line.strip() for line in p.stdout.splitlines() if line.strip()]


def readme_tools() -> dict[str, str]:
    """tool name -> status word ('implemented', 'planned', ...) from the table of docs/design.md section 8."""
    text = (ROOT / "docs" / "design.md").read_text(encoding="utf-8")
    section = text.split("## 8. MCP tools", 1)[1].split("\n## 9.", 1)[0]
    out: dict[str, str] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not cells[0].startswith("`"):
            continue
        status = re.sub(r"[*_`]", "", cells[2]).lower().split("(")[0].strip()
        for name in re.findall(r"`(\w+)\(", cells[0]):
            out[name] = status
    return out


def golden_tools() -> dict[str, list[str]]:
    used: dict[str, list[str]] = {}
    for f in sorted((ROOT / "evals").glob("*/golden_questions.yml")):
        for q in yaml.safe_load(f.read_text(encoding="utf-8"))["questions"]:
            used.setdefault(q["tool"], []).append(f"{f.parent.name}::{q['id']}")
    return used


def test_server_list_tools_matches_tool_names_constant():
    from fdp_mcp import server

    assert sorted(server_tools()) == sorted(server.TOOL_NAMES)


def test_readme_table_is_parsed():
    t = readme_tools()
    assert len(t) >= 20 and t["query_metrics"] == "implemented", t


def test_registered_tools_equal_readme_implemented_tools():
    registered, table = set(server_tools()), readme_tools()
    implemented = {n for n, s in table.items() if s.startswith("implemented")}
    problems = []
    if registered - implemented:
        problems.append(f"registered in server.py but not 'implemented' in docs/design.md section 8: "
                        f"{sorted((n, table.get(n, 'missing from table')) for n in registered - implemented)}")
    if implemented - registered:
        problems.append(f"'implemented' in docs/design.md section 8 but not registered in server.py: {sorted(implemented - registered)}")
    assert not problems, "; ".join(problems)


def test_every_registered_tool_has_a_golden_question():
    used = golden_tools()
    untested = sorted(set(server_tools()) - set(used))
    assert not untested, f"tools registered in the server with no golden question (add one under evals/): {untested}"
    unknown = sorted(set(used) - set(server_tools()))
    assert not unknown, f"golden questions call tools that are not registered: {unknown}"
