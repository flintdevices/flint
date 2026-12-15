# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

The architecture, tool contract, non-negotiable rules, and working style above
are shared with every AI agent working in this repo — see
[AGENTS.md](AGENTS.md), the canonical source. Everything below is specific to
Claude Code.

## Claude Code project assets

- `.claude/commands/` — slash commands: `/changelog`, `/shell-tool`, `/tool-review`, `/ui-review`, `/i18n-sync`
- `.claude/skills/` — `pixie-screen-authoring`, `pixie-widget-authoring`, `shell-tool-implementation`, `tool-logic-review`, `ui-implementation`, `ui-review`, `i18n-sync`
- ADRs: use the `adr-reader` skill to load only the relevant ADR context before an architectural decision, and `adr-writer` to record a new one in `adr/INDEX.md`.
- Porting a feature from ESP32Marauder, Bruce, or Raspyjack: use the `port-to-flint` skill (personal, not in this repo) or the `/port` command if present locally — see [docs/contributing.md](docs/contributing.md#developer-tooling-port-command).
