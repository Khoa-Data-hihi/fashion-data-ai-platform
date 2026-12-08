---
name: run-phase
description: Orchestrates one roadmap phase of fashion-data-ai-platform from its plan in agentic/plans/ — reads the plan, delegates each step to the right subagent (data-engineer, app-engineer, semantic-steward, business-analyst, ui-ux-builder, qa-eval-engineer, code-reviewer, alignment-auditor, docs-writer), enforces the gates, and closes the phase with verification, an alignment audit, a build-log entry and a retro. Use it whenever the user says "run / start / continue phase N", "execute the plan", "làm phase N", or asks to build the next part of the roadmap.
---

# Run a phase

The main session is the **orchestrator**. Subagents can't spawn other subagents, so you delegate, collect
results, and decide what happens next. Your value is sequencing and gatekeeping, not doing every step yourself.

## 1. Load the plan
- Open `agentic/plans/phase-NN-*.md`. If the user didn't name a phase, pick the first one whose last
  `logs/build-log.md` entry isn't ✅ done, and say which one you chose.
- Read only the `docs/design.md` sections the plan lists. Check the "Entry criteria" — if one is not met, stop and tell the user.

## 2. Make a task list
One todo per plan step, in plan order, with the owner agent in the title (e.g. `[data-engineer] silver models`).
Steps marked *parallel* may be delegated in the same turn; everything else runs in order.

## 3. Delegate
For each step, call the owner subagent with a self-contained prompt:
- the step's goal and acceptance check, copied from the plan;
- the exact files/sections to read and to write;
- the skill(s) the plan names for that step;
- "Report back with: files changed, commands run → results, open questions, the build-log entry text."

Don't paste large docs into prompts — give paths. After each result, check it against the step's acceptance check
before moving on. If it fails twice, stop and ask the user rather than looping.

## 4. Gates (in this order, every phase)
1. `qa-eval-engineer` runs the plan's checks via `ops-verify-and-log`.
2. `code-reviewer` reviews the phase's changes; blockers go back to the owner agent.
3. `alignment-auditor` runs `audit-alignment` for the phase scope.
4. `docs-writer` updates README and `docs/` where behaviour changed and writes `agentic/retros/phase-NN.md`.

A gate that fails is recorded, fixed by the owner, and re-run. Hooks only warn; the gates are where you decide.

## 5. Close
- Ensure one build-log entry summarises the phase (✅ / ⚠️ / ❌, with the checks and their results).
- If the Airflow DAG gains a stage this phase, confirm `FDP_STAGES` default was updated (`build-airflow-dag`).
- Tell the user: what was built, check results, alignment verdict, decisions needing their input, the next phase.
- After a phase **group** (e.g. 0-4) run a **docs-sync pass** (`docs-writer`): `docs/status.md`, `docs/decisions.md`, conventions, skills, domain docs, retro. Fix the alignment report's documentation findings once, not after every phase.

## When subagent types are not registered
Skills and agents created in the current session may not be registered ("Agent type not found"). Fallback that worked in Phases 0-4:
- Spawn **general-purpose** agents and tell each to read `.claude/agents/<name>.md` (and the skill it needs) first and act as that agent: same role, same owned paths, same report format.
- **One writer of `logs/build-log.md` and `notes/overnight-notes.md`: the orchestrator.** Agents report back; parallel writers collide.
- **Two agents that both need DuckDB** (dbt build vs MCP development, a scale test vs a verification) work on separate warehouse files (`warehouse/db/_mcp_dev.duckdb`, a scale file) and separate `--target-path`s; delete the copies at the end.
- The orchestrator re-runs the key checks itself before logging (agents' reports are not evidence); log failures as they are.
- Restarting Claude Code once registers the native agents and skills.

## Resumability (lesson from Phase 6)
- A rate limit kills in-flight agents and their reports are the only record of their work. Keep phases small; **write `notes/overnight-notes.md` and the build-log entry after each phase or batch**, before launching the next one.
- **One agent edits `server.py` / `tools.py` per round**; parallel agents work in new files and the orchestrator wires them in afterwards.
- After an interruption, verify what was saved (file listing newer than the last verify log), then relaunch from scratch (`ops-verify-and-log`).
