# ADR-0003

Title: UI layer screen protocol, AppShell navigation, and Theme dataclass
Status: Accepted
Category: Architecture
Tags: [ui, screens, navigation, theme, design-system]
Keywords: screen, protocol, appshell, navstack, theme, statusbar, toolscreen, formscreenbase
Summary: All UI screens implement the Screen protocol (module_name, render, on_key). AppShell owns a NavStack and drives the render/input loop; it overlays StatusBar on every frame. Theme is a single frozen dataclass passed through the call chain instead of importing tokens at every call site.
Related: ADR-0001
Date: 2026-06-12

---

## Context

The original UI layer had no formal screen contract. Tools returned PIL images directly, navigation state was scattered across the shell module, and color/spacing tokens were imported individually at each call site. As the tool count grew this produced duplicated layout logic, inconsistent headers, and no clear boundary between "draw a frame" and "manage navigation".

## Decision

1. **Screen protocol** (`flint/ui/screen.py`): every navigable unit implements three members — `module_name: str`, `render(draw, img, theme)`, and `on_key(key) -> str | None`. Returning `"BACK"` pops the screen; `"RELOAD"` bubbles to the main loop. Tools never subclass a concrete base class to be a screen — they satisfy the protocol structurally.

2. **NavStack** (`flint/ui/nav_stack.py`): a plain push/pop stack of `Screen` objects. No routing logic, no history management.

3. **AppShell** (`flint/ui/app_shell.py`): owns the `NavStack` and a `StatusBar` instance. `render()` calls the top screen's `render()` then overlays the status bar. `on_key()` delegates to the top screen and handles `"BACK"` pop and `destroy()` lifecycle call automatically. Tool code never pushes/pops the stack directly.

4. **ToolScreen** (`flint/ui/tool_screen.py`): adapts a `FlintTool` to the `Screen` protocol. Calls `tool.init(ctx)` in `__init__`, wraps `render`/`on_key` with exception handling (renders an error overlay on failure), and calls `tool.deinit` in `destroy()`.

5. **Theme dataclass** (`flint/ui/theme.py`): a frozen dataclass of color, typography, and spacing tokens. Passed as the `theme` argument through `AppShell → screen.render → widget.render`. Primitives are still sourced from `flint.display.theme`; `Theme` re-exports them as typed fields. No hardcoded hex or px values in tool or screen code.

6. **StatusBar** (`flint/ui/status_bar.py`): always rendered by `AppShell` — screens do not draw the header themselves. Displays module name, time, battery, and FA glyph status icons sourced from `ctx.status_icons`.

7. **FormScreenBase** (`flint/ui/screens/form_screen_base.py`): the single base class for any key-value form screen. Owns scrollable rows, focus, inline `StringEditor`, scrollbar, button row, and `render_key_hints` footer. `HwSettingsBase` extends it for hardware configuration screens. `ParamDef` is an alias for `FormRow`.

## Consequences

- Every tool gets a consistent status bar and error overlay for free.
- Navigation is a stack operation in one place; adding sub-screens (settings, confirmations) requires only a push.
- `Theme` injection means all visual constants can be changed at runtime (e.g. swapping a dark/light theme) without touching individual screens.
- `FormScreenBase` eliminates duplicated form scaffolding; subclasses declare rows and override `_key_hints()` only.
- The `Screen` protocol is structural — existing screens that satisfy it without inheriting are valid without changes.

## Alternatives Considered

1. **Flat render function per tool** — no protocol, shell calls `tool.render()` directly. Rejected: no uniform way to overlay the status bar or catch render exceptions; navigation state stays in the shell module and grows unmanageable.

2. **Abstract base class instead of Protocol** — forces inheritance, prevents structural compliance, breaks tools that already satisfy the interface. Rejected in favour of `@runtime_checkable Protocol`.

3. **Pass individual theme tokens as kwargs** — every call site imports from `flint.display.theme` directly. Rejected: coupling is diffuse, renaming a token requires grep-and-replace across the codebase, and runtime theme swapping is impossible.
