"""MCP prompts from the analysis skills: one prompt per `.claude/skills/analysis-*/SKILL.md` (docs/design.md 13.3).

`discover_analysis_skills(root)` reads each skill (name, description, the `## Inputs` list `- name: description`);
`register_prompts(server)` registers one prompt per skill on an MCP server (`server.prompt()` decorator of
`mcp.server.mcpserver.MCPServer`). Prompt name = skill name with '-' -> '_' (analysis-why-sales-changed ->
analysis_why_sales_changed); arguments = the skill's inputs plus `focus` (free text), all optional strings. The prompt
text is the skill with the supplied inputs filled in at the top, so Claude Desktop / Code run the same packaged workflow.
"""
from __future__ import annotations

import inspect
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import Field

_FM = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_INPUT = re.compile(r"^\s*[-*]\s+[`*]*([A-Za-z_][\w-]*)[`*]*\s*(?::|\u2014|\u2013| - )\s*(.+?)\s*$")
FOCUS = "focus"
MAX_INPUT_CHARS = 200          # one input value, after collapsing to a single line
MAX_FOCUS_CHARS = 500


class PromptNameCollision(ValueError):
    """Two skills map to the same prompt name (e.g. analysis-a-b and analysis_a_b)."""


@dataclass
class Skill:
    name: str
    description: str
    inputs: list[tuple[str, str]] = field(default_factory=list)
    text: str = ""                                   # the skill body (front matter removed)
    path: Path | None = None

    @property
    def prompt_name(self) -> str:
        return prompt_name(self.name)


def prompt_name(skill_name: str) -> str:
    return re.sub(r"[^0-9A-Za-z_]", "_", skill_name)


def _inputs(body: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    in_section = False
    for line in body.splitlines():
        if re.match(r"^##\s+Inputs\b", line):
            in_section = True
            continue
        if in_section and re.match(r"^#{1,2}\s", line):
            break
        m = _INPUT.match(line) if in_section else None
        if m and m.group(1) not in {n for n, _ in out}:
            out.append((m.group(1), m.group(2)))
    return out


def parse_skill(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8")
    m = _FM.match(text)
    meta = yaml.safe_load(m.group(1)) if m else {}
    meta = meta if isinstance(meta, dict) else {}
    body = text[m.end():] if m else text
    name = str(meta.get("name") or path.parent.name)
    return Skill(name, " ".join(str(meta.get("description") or "").split()), _inputs(body), body.strip(), path)


def default_skills_root() -> Path:
    from .env import find_repo_root

    return find_repo_root() / ".claude" / "skills"


def discover_analysis_skills(root: Path | None = None) -> list[Skill]:
    """Skills named analysis-* under `root` (default: the repo's .claude/skills), sorted by name. A malformed SKILL.md
    (unreadable, bad YAML front matter) is skipped with a warning on stderr: it never stops the server from starting."""
    base = Path(root) if root is not None else default_skills_root()
    skills = []
    for p in sorted(base.glob("analysis-*/SKILL.md")):
        try:
            skills.append(parse_skill(p))
        except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
            print(f"warning: prompt skipped: {p.parent.name}/SKILL.md is malformed ({type(exc).__name__}: "
                  f"{str(exc).splitlines()[0][:120] if str(exc) else ''})", file=sys.stderr)
    return sorted(skills, key=lambda s: s.name)


def _one_line(value: str | None, cap: int) -> str:
    """Collapse every run of whitespace (newlines included) to one space and cap the length: an input value can never
    start a new line, heading or list item in the prompt."""
    text = " ".join(str(value or "").split())
    return text[:cap].rstrip() + (" ..." if len(text) > cap else "")


def render_prompt(skill: Skill, values: dict[str, str | None]) -> str:
    """The skill text with the supplied inputs (and focus) filled in at the top."""
    lines = [f"Run the packaged analysis `{skill.name}` with these inputs:"]
    for name, desc in skill.inputs:
        v = _one_line(values.get(name), MAX_INPUT_CHARS)
        lines.append(f"- {name}: {v if v else '(not supplied: use the skill defaults or ask the user)'}  [{desc}]")
    focus = _one_line(values.get(FOCUS), MAX_FOCUS_CHARS)
    if focus:
        lines.append(f"- focus: {focus}")
    return "\n".join(lines) + "\n\n---\n\n" + skill.text


def make_prompt_fn(skill: Skill):
    """A function whose signature is the skill's inputs + focus (optional strings): what the MCP prompt API introspects."""
    names = [n for n, _ in skill.inputs if n != FOCUS]
    params, annotations = [], {}
    arg_names = {}
    for n in names:
        py = re.sub(r"\W", "_", n)
        if py in arg_names or not py.isidentifier():
            continue
        arg_names[py] = n
    desc = dict(skill.inputs)
    for py, orig in arg_names.items():
        ann = Annotated[str, Field(description=desc.get(orig, ""))]
        params.append(inspect.Parameter(py, inspect.Parameter.POSITIONAL_OR_KEYWORD, default="", annotation=ann))
        annotations[py] = ann
    focus_ann = Annotated[str, Field(description="Optional free-text focus or extra instruction")]
    params.append(inspect.Parameter(FOCUS, inspect.Parameter.POSITIONAL_OR_KEYWORD, default="", annotation=focus_ann))
    annotations[FOCUS] = focus_ann

    def fn(**kwargs: str) -> str:
        values = {arg_names.get(k, k): v for k, v in kwargs.items()}
        return render_prompt(skill, values)

    fn.__name__ = skill.prompt_name
    fn.__qualname__ = skill.prompt_name
    fn.__doc__ = skill.description
    fn.__signature__ = inspect.Signature(params, return_annotation=str)          # type: ignore[attr-defined]
    fn.__annotations__ = {**annotations, "return": str}
    return fn


def register_prompts(server: Any, root: Path | None = None) -> list[str]:
    """Register one prompt per analysis skill on `server` (needs `server.prompt(name=, description=)`); returns the names."""
    names = []
    skills = discover_analysis_skills(root)
    owner: dict[str, str] = {}
    for skill in skills:
        if skill.prompt_name in owner:
            raise PromptNameCollision(f"prompt name {skill.prompt_name!r} is produced by two skills: "
                                      f"{owner[skill.prompt_name]!r} and {skill.name!r}; rename one of them")
        owner[skill.prompt_name] = skill.name
    for skill in skills:
        fn = make_prompt_fn(skill)
        server.prompt(name=skill.prompt_name, title=skill.name, description=skill.description)(fn)
        names.append(skill.prompt_name)
    return names
