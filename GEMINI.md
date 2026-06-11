# flint: AI Engineering & Architecture Guidance

This file provides foundational mandates for AI-driven development within the `flint` project. It complements the general system instructions by providing repo-specific context.

## Core Development Commands

Always use these commands for setup, verification, and execution:

```bash
make setup      # Create venv, install deps, verify pygame
make run        # Emulator mode (pygame window, mock HAL)
make test       # Run pytest suite (no hardware needed)
make lint       # Run ruff + mypy (must pass before changes are complete)
```

## Architectural Principles & Non-Negotiables

- **HAL Isolation:** Tools MUST access hardware exclusively via the HAL (`flint_ctx` / `flint/hal/`). Direct hardware access is strictly forbidden.
- **Mock First:** Every HAL function MUST have both a real implementation and a corresponding mock in `flint/hal/mock/`. Changes to HAL without mocks will be rejected.
- **Tool Performance:** `init()` methods must return in < 16ms. Offload long operations to background threads.
- **Idempotency:** `deinit()` MUST be idempotent and safe to call even if `init()` partially failed.
- **Security:** Use `hal_sys_exec` or subprocess calls with `argv[]` only. NEVER use shell string interpolation.
- **Layer Integrity:** Respect the established layer boundaries (Display, Input, Shell, HAL, Core, Web, Tools).

## Tool Development Contract

When adding or modifying tools:
- Decorate classes with `@flint_tool`.
- Required attributes: `id` ([a-z0-9_], max 32 chars), `name`, `category`.
- Implement: `init`, `deinit`, `render`, `on_key`.
- Use `ShellTool` for wrapping Linux CLI utilities, providing a `tool_yaml` path.
- Generate YAML skeletons using `python tools/scripts/gen_yaml.py <binary>`.

## AI Workflow & Standards

- **Verification:** After any code change, you MUST run `make lint` and `make test`. A task is only complete when both pass.
- **Commit Convention:** Follow `type(scope): description` (e.g., `feat(wifi): add deauth attack tool`).
- **Research Phase:** Before implementation, reproduction of reported issues is mandatory.
- **Design Mode:** For architectural changes or new features, use `enter_plan_mode` to draft a design doc for approval.
- **Architect Role:** Operate as a skeptical senior architect. Challenge premature complexity and ensure honesty in scope. If hardware behavior is unknown, state it explicitly—do not assume.

## Documentation References

- `docs/architecture.md`: Detailed threading model and layer decisions.
- `docs/tool-development.md`: Step-by-step guide for tool creation.
- `docs/contributing.md`: PR process and coding style.

## ADRs

Consult `adr/INDEX.md` before architectural decisions, library choices, infrastructure changes, or anything with lasting impact.
Use the `adr-reader` skill to load only the relevant context.
Use the `adr-writer` skill to record new decisions.
