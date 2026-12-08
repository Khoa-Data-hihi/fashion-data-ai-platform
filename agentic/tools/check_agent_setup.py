"""Check that the agent setup of fashion-data-ai-platform is internally consistent.

Checks
1. Every .claude/agents/*.md has front matter with name == file name, a description and a tools line.
2. Every .claude/skills/<dir>/SKILL.md has name == dir, a description (<= 1024 chars), body < 500 lines.
3. Skills named in agent files and phase plans exist (analysis-* skills are allowed as "planned").
4. Agents named in phase plans exist.
5. docs/design.md §14.4 roster, agentic/README.md and AGENTS.md mention exactly the existing agents.
6. Hook scripts referenced in .claude/settings.json exist and compile.

Usage: python agentic/tools/check_agent_setup.py   (exit 1 on any FAIL)
"""
from __future__ import annotations

import json
import py_compile
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252

ROOT = Path(__file__).resolve().parents[2]
AGENTS_DIR = ROOT / ".claude" / "agents"
SKILLS_DIR = ROOT / ".claude" / "skills"
PLANS_DIR = ROOT / "agentic" / "plans"
SKILL_PREFIXES = ("build-", "analysis-", "ops-", "review-", "audit-", "optimize-", "run-")
PLANNED_PREFIXES = ("analysis-",)  # created in Phase 6
AGENT_SUFFIXES = ("-engineer", "-steward", "-analyst", "-builder", "-reviewer", "-auditor", "-writer")

results: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    results.append((ok, name, detail))


def front_matter(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, m.group(2)


def backticked(text: str) -> set[str]:
    return set(re.findall(r"`([a-z0-9][a-z0-9-]+)`", text))


# 1. agents
agents = {}
for path in sorted(AGENTS_DIR.glob("*.md")):
    meta, body = front_matter(path)
    agents[path.stem] = body
    problems = []
    if meta.get("name") != path.stem:
        problems.append(f"name={meta.get('name')!r}")
    if len(meta.get("description", "")) < 50:
        problems.append("description missing/too short")
    if not meta.get("tools"):
        problems.append("tools missing")
    check(not problems, f"agent {path.stem}", ", ".join(problems))

# 2. skills
skills = {}
for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
    meta, body = front_matter(path)
    name = path.parent.name
    skills[name] = body
    problems = []
    if meta.get("name") != name:
        problems.append(f"name={meta.get('name')!r}")
    desc = meta.get("description", "")
    if not 50 <= len(desc) <= 1024:
        problems.append(f"description length {len(desc)}")
    if len(body.splitlines()) >= 500:
        problems.append("body >= 500 lines")
    check(not problems, f"skill {name}", ", ".join(problems))


def skill_refs(text: str) -> set[str]:
    return {t for t in backticked(text) if t.startswith(SKILL_PREFIXES)}


def missing_skills(refs: set[str]) -> list[str]:
    return sorted(r for r in refs if r not in skills and not r.startswith(PLANNED_PREFIXES))


# 3. skills referenced by agents exist
for name, body in agents.items():
    miss = missing_skills(skill_refs(body))
    check(not miss, f"agent {name} → skills exist", f"missing: {miss}" if miss else "")

# 3b. skills referenced by other skills exist
for name, body in skills.items():
    miss = missing_skills(skill_refs(body) - {name})
    check(not miss, f"skill {name} → skills exist", f"missing: {miss}" if miss else "")

# 4. plans reference existing agents and skills
agent_names = set(agents)
for path in sorted(PLANS_DIR.glob("phase-*.md")):
    text = path.read_text(encoding="utf-8")
    miss_s = missing_skills(skill_refs(text))
    names = backticked(text)
    agent_like = {n for n in names if n.endswith(AGENT_SUFFIXES)}
    miss_a = sorted(agent_like - agent_names)
    ok = not miss_s and not miss_a
    check(ok, f"plan {path.name}", f"missing skills {miss_s}; missing agents {miss_a}" if not ok else "")

# 5. rosters mention exactly the existing agents
def roster(path: Path, section: str | None = None) -> set[str]:
    text = path.read_text(encoding="utf-8")
    if section:
        start = text.find(section)
        end = text.find("\n### ", start + len(section))
        text = text[start:end if end != -1 else None]
    return {t for t in backticked(text) if t in agent_names or t.endswith(AGENT_SUFFIXES)}


for label, path, section in [
    ("design §14.4 roster", ROOT / "docs" / "design.md", "### 14.4"),
    ("agentic/README.md roster", ROOT / "agentic" / "README.md", "## The agents"),
    ("AGENTS.md", ROOT / "AGENTS.md", None),
]:
    if not path.exists():
        check(False, label, "file missing")
        continue
    found = roster(path, section)
    extra, missing = sorted(found - agent_names), sorted(agent_names - found)
    check(not extra and not missing, label, f"unknown: {extra}; not mentioned: {missing}" if extra or missing else f"{len(found)} agents")

# 6. hooks
settings = ROOT / ".claude" / "settings.json"
try:
    data = json.loads(settings.read_text(encoding="utf-8"))
    commands = [h["command"] for groups in data.get("hooks", {}).values() for g in groups for h in g.get("hooks", [])]
    for cmd in commands:
        m = re.search(r"\$CLAUDE_PROJECT_DIR/([^\"']+\.py)", cmd)
        script = ROOT / m.group(1) if m else None
        ok = bool(script and script.exists())
        if ok:
            try:
                py_compile.compile(str(script), doraise=True)
            except py_compile.PyCompileError as exc:
                ok = False
                cmd = f"{cmd} ({exc.msg})"
        check(ok, f"hook {m.group(1) if m else cmd}", "" if ok else "missing or does not compile")
except (OSError, json.JSONDecodeError, KeyError) as exc:
    check(False, ".claude/settings.json", str(exc))

for ok, name, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
passed = sum(ok for ok, _, _ in results)
print(f"\n{passed}/{len(results)} checks passed · {len(agents)} agents · {len(skills)} skills")
sys.exit(0 if passed == len(results) else 1)
