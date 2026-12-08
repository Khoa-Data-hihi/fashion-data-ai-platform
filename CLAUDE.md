@AGENTS.md

## Claude Code specifics
- Subagents live in `.claude/agents/`, skills in `.claude/skills/`, hooks in `.claude/settings.json` (warn only).
- To run a roadmap phase, use the `run-phase` skill with the plan in `agentic/plans/`. The main session is the
  orchestrator: it delegates to subagents (they cannot spawn other subagents) and closes each phase with
  `alignment-auditor` + a build-log entry.
- Reply to the user in Vietnamese; write code, docs and logs in English.
