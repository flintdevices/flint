# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

The architecture, tool contract, non-negotiable rules, and working style above
are shared with every AI agent working in this repo — see
[AGENTS.md](AGENTS.md), the canonical source. Everything below is specific to
Claude Code.

## Where to record changes

Add or change project guidance in [AGENTS.md](AGENTS.md), never in this file, so
every agent gets it. This file holds only what works in Claude Code alone.

## Claude Code project assets

- `.claude/commands/` — slash commands: `/changelog`, `/shell-tool`, `/tool-review`, `/ui-review`, `/i18n-sync`
- `.claude/skills/` — loaded through the `Skill` tool; see "Task guides" in [AGENTS.md](AGENTS.md#task-guides)
