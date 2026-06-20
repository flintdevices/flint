# ADR-0011

Title: ShellTool footer standard — RichOutputScreen owns its footer; _start_run must not be copy-pasted
Status: Accepted
Category: Architecture
Tags: [ui, shell-tool, footer, key-hints, rich-output-screen, output-screen]
Keywords: shell_tool, _start_run, render_key_hints, RichOutputScreen, OutputScreen, footer, LEFT, RIGHT, BACK, process_runner, key hints
Summary: `RichOutputScreen` and `OutputScreen` render their own footers (including BACK and screen-navigation hints) as part of their `render()` contract. ShellTool subclasses must never duplicate `_start_run` boilerplate — only override `_build_argv` or call `super()._start_run()`. Tools that need only a different argv must override `_build_argv`, not `_start_run`.
Related: ADR-0003, ADR-0010
Date: 2026-06-20

---

## Context

`ShellTool` is the base class for all tools that wrap a Linux CLI binary. It provides a full `_start_run()` implementation that:
- Creates `OutputScreen` instances
- Starts the worker thread
- Routes `on_line` callbacks to screens
- Honours `process_runner` injection for testability

A recurring pattern has appeared across the codebase: subclasses copy-paste the entire `_start_run` body to build a custom `argv`, replacing the single call to `self._param_screen.build_argv()`. This causes three concrete problems:

1. **`process_runner` injection is silently bypassed.** The base `_start_run` checks `getattr(ctx, "process_runner", None)` before falling back to `ctx.hal.sys_spawn`. All copy-pasted overrides call `ctx.hal.sys_spawn` directly, breaking integration tests that inject a `MockProcessRunner`.

2. **Footer rendered twice / not at standard.** `RichOutputScreen._render_footer` draws `[◄ ►] SCREENS` and `[BACK]` using raw `draw.text()` — bypassing `render_key_hints`. `OutputScreen` similarly has its own inline footer. Tools that construct these screens must not add a second `render_key_hints` call in their own `render()` — the screen owns its footer.

3. **Dead code proliferation.** Every copy-paste brings ~35 lines of identical thread + exception boilerplate, which drifts out of sync with the base class over time (missing `daemon=True`, missing `finish()` calls, etc.).

Affected tools at time of writing (copy-pasted `_start_run` without `process_runner` support):
- `tools/ble/shell_tools/bluetoothctl.py`
- `tools/ble/shell_tools/gatttool.py`
- `tools/wifi/shell_tools/aireplay_ng.py`
- `tools/wifi/shell_tools/airmon_ng.py`
- `tools/wifi/shell_tools/iw.py`
- `tools/wifi/shell_tools/nmcli.py`

Tools with rich output that also copy-paste `_start_run` (but add `_build_output_screens`):
- `tools/net/shell_tools/ping.py`
- `tools/net/shell_tools/arp_scan.py`
- `tools/net/shell_tools/mtr.py`
- `tools/net/shell_tools/nmap.py`
- `tools/wifi/shell_tools/airodump_ng.py`

## Decision

### 1. Screen owns its footer — tools must not re-render key hints for ShellTool output

`OutputScreen` and `RichOutputScreen` render their own footers as part of their `render()` contract. A `ShellTool` subclass must never add a `render()` override that calls `render_key_hints` for the output phase. The footers are:

- `OutputScreen`: `[BACK] Stop` (running) / `[BACK] Back` (done)
- `RichOutputScreen`: `[◄ ►] SCREENS` on the left, `[BACK]` on the right

These are non-negotiable and must not be supplemented or replaced by the tool.

**Note:** `RichOutputScreen._render_footer` currently uses raw `draw.text()` rather than `render_key_hints`. This is a tracked inconsistency (see Consequences). It does not change the rule above — the screen still owns the footer.

### 2. argv customisation goes in `_build_argv`, not `_start_run`

When a tool needs to build a non-trivial `argv` that cannot be expressed through `args_order` in the YAML:

```python
# CORRECT
def _build_argv(self) -> list[str]:
    v = self._param_screen.values  # type: ignore[union-attr]
    ...
    return ["binary", flag, value]
```

The base `_start_run` calls `self._param_screen.build_argv()` by default. To use a custom argv, override `_build_argv` and call it from a minimal `_start_run` override that immediately delegates thread management to the base:

```python
def _start_run(self) -> None:
    assert self._param_screen is not None
    assert self._ctx is not None
    argv = self._build_argv()
    # delegate everything else to base, substituting argv
    self._run_argv(argv)
```

Where `_run_argv(argv)` is a protected helper on `ShellTool` (to be added) that contains the thread + screen + exception boilerplate with `process_runner` support.

### 3. Rich-output tools override `_build_output_screens`, not `_start_run`

Tools that need `RichOutputScreen` instead of plain `OutputScreen` override `_build_output_screens(self, ...) -> list` and call it from a thin `_start_run` that still delegates thread management to the base. The base class will be extended with a `_build_output_screens` hook so the thread boilerplate does not need duplication.

### 4. Enforcement

- PR review checklist item: "No `_start_run` override that contains `threading.Thread` or `sys_spawn`."
- `tools/CLAUDE.md` updated with explicit prohibition and the correct pattern.

## Consequences

- All six simple copy-paste tools must be refactored to use `_build_argv` only.
- All five rich-output tools must be refactored once `ShellTool` exposes the `_build_output_screens` hook.
- `ShellTool` requires a `_run_argv(argv)` protected method and a `_build_output_screens` hook.
- `RichOutputScreen._render_footer` should eventually be ported to `render_key_hints` for consistency with ADR-0010's SoftKeyBar direction, but this is tracked separately and does not block this ADR.

## Alternatives Considered

1. **Accept copy-paste as "explicit is better than implicit"** — rejected because it systematically breaks `process_runner` injection, silently regressing testability on every new tool.

2. **Add a lint rule banning `threading.Thread` in subclasses** — viable as a safety net but not sufficient alone; the root cause is missing base-class hooks, not lack of enforcement.

3. **Move thread boilerplate into a standalone `ShellRunner` helper** — over-engineering for the current scale; a protected `_run_argv` method on `ShellTool` achieves the same with less indirection.
