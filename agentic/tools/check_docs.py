"""Check every Markdown file of the repo: balanced code fences, in-file anchors, relative links.
For README.md also: sections numbered 1..N without gaps and every §N reference exists.

Usage: python agentic/tools/check_docs.py   (exit 1 on any FAIL)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252

ROOT = Path(__file__).resolve().parents[2]
SKIP = {".git", ".venv", ".venv-wsl", "node_modules", "var", "db", "raw", "landing", "target", "dbt_packages"}


def slug(heading: str) -> str:
    text = re.sub(r"^#+ ", "", heading).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def headings_outside_fences(lines: list[str]) -> tuple[list[str], bool]:
    in_fence, found = False, []
    for line in lines:
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and re.match(r"^#{1,6} ", line):
            found.append(line)
    return found, in_fence


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", text)


results: list[tuple[bool, str, str]] = []
files = [p for p in ROOT.rglob("*.md") if not set(p.relative_to(ROOT).parts) & SKIP]
for path in sorted(files):
    rel = path.relative_to(ROOT).as_posix()
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    heads, unbalanced = headings_outside_fences(lines)
    problems = []
    if unbalanced:
        problems.append("unbalanced code fence")
    prose = strip_code(text)
    slugs = {slug(h) for h in heads}
    for anchor in re.findall(r"\]\(#([^)]+)\)", prose):
        if anchor not in slugs:
            problems.append(f"anchor #{anchor}")
    for link in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", prose):
        if re.match(r"^[a-z]+:", link):
            continue  # http:, https:, mailto:
        if not (path.parent / link).exists():
            problems.append(f"link {link}")
    if rel == "docs/design.md":
        nums = [int(m.group(1)) for h in heads if (m := re.match(r"^## (\d+)\. ", h))]
        if nums != list(range(1, len(nums) + 1)):
            problems.append(f"section numbers {nums}")
        ids = {m.group(1) for h in heads if (m := re.match(r"^#{2,3} (\d+(?:\.\d+)?)", h))}
        bad = sorted(r for r in set(re.findall(r"§(\d+(?:\.\d+)?)", text)) if r not in ids)
        if bad:
            problems.append(f"§ refs {bad}")
    results.append((not problems, rel, "; ".join(problems)))

for ok, rel, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {rel}" + (f"  ({detail})" if detail else ""))
passed = sum(ok for ok, _, _ in results)
print(f"\n{passed}/{len(results)} files passed")
sys.exit(0 if passed == len(results) else 1)
