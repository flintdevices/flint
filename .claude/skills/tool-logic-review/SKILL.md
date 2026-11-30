---
name: tool-logic-review
description: Use when asked to review the functional correctness of a flint tool — logic bugs, missing flows, dead code, thread-safety issues, incomplete state machines, incorrect HAL usage, or gaps between what the tool claims to do and what it actually does.
---

# Tool Logic Review

## Overview

Reviews a flint tool for functional correctness: does it actually do what it advertises? Finds logic bugs, missing paths, dead code, threading hazards, and HAL misuse — not style or UI layout issues.

## How to Run a Review

1. Read the tool file completely before forming conclusions.
2. Understand the tool's stated purpose (id, name, category, any docstring).
3. Work through each checklist section below.
4. Report only **confirmed** issues — cite file:line for every finding.
5. Categorize severity: **BUG** (breaks functionality), **RISK** (data loss / crash under load), **DEAD** (unreachable code), **GAP** (promised feature not implemented).

---

## Checklist

### 1. State machine completeness

- All states defined? List every `_active`, `_view`, `_mode` value and verify each has a `render` branch and key handler.
- State transitions reachable from the initial state?
- Any state that can be entered but never exited (stuck)?
- `on_key` returning `"BACK"` propagated up to the shell? (Only `on_key` returning that string causes shell navigation; silently doing nothing is a bug.)

### 2. Thread safety

- Every shared mutable attribute (`_cameras`, `_stats`, `_alerts`, etc.) accessed under `self._lock` in both the worker and the main thread?
- `_stop` flag checked inside every loop iteration in the worker?
- Worker started multiple times if `on_key("OK")` called while already running? Guard: `if not self._scanning` / `if not self._running`.
- `deinit` called while a worker thread is still running — does the worker observe the stop flag promptly?
- Results written from the worker thread to display-read attributes atomically (copy under lock before read, not field-by-field)?

### 3. init / deinit contract

- `init` does no blocking I/O? (HAL calls allowed only if they return in < 16 ms.)
- `deinit` sets stop flags **and** cleans up ephemeral state (`_ctx = None`, etc.) so a subsequent `init` starts clean?
- Resources released even when `init` fails mid-way?

### 4. HAL usage

- All hardware calls go through `ctx.hal.*`? No direct `subprocess`, `socket`, or `os` calls for hardware operations.
- Exception: `socket` for network I/O in worker threads is allowed (tool-level network code, not system-level HAL bypasses).
- `sys_exec` called with `list[str]` argv — never string interpolation or shell=True?
- `ctx` stored as `self._ctx` and checked for `None` before use in worker threads (worker may outlive the tool screen)?

### 5. Worker thread correctness

- `finally: self._running = False` (or equivalent) so the tool never appears stuck after an exception?
- Network/IO operations inside workers, not in `render()` or `on_key()`?
- `daemon=True` on all threads (so they don't block process exit)?
- Worker produces results to a shared structure that `render()` reads — not calling `render()` directly from the worker?

### 6. Claimed features vs. actual implementation

- List every capability the tool name / docstring / UI implies.
- Verify each is actually implemented end-to-end.

Common gaps to check:

| Claimed | What to verify |
|---------|----------------|
| Saves loot / export | `_save_loot` / `_export_loot` actually called; storage HAL used correctly |
| Credential testing | Loop iterates all creds, result stored, displayed |
| Stream detection | RTSP and MJPEG paths both exercised |
| Training / ML | Model save/load roundtrip; training worker guards min sample count |
| Stop / abort | Stop flag exits ALL loops (nested loops must each check it) |
| Keyboard-less device | Every action reachable via OK + arrows (slot keys 4–8 are shortcuts), not only alpha keys |

### 7. Dead code

- Methods defined but never called from `on_key`, `render`, `init`, `deinit`, or a worker?
- Branches under conditions that can never be true given the type constraints?
- Imports that are never used (flag for lint, but also indicates incomplete feature)?

### 8. Scroll and index safety

- `_scroll` / `_selected_idx` clamped on both sides before rendering?
- Clamp updated when underlying list shrinks (e.g., after `clear()`)?
- `rows[idx]` access guarded by `idx < len(rows)`?

### 9. Error surface

- Exceptions in workers caught and surfaced to the UI (not silently swallowed)?
- Error state displayed and clearable by the user?
- No `except Exception: pass` that hides a real failure? (Acceptable only for best-effort cleanup paths.)

### 10. Key hints vs. actual behaviour

- Every hint in `render_key_hints(...)` corresponds to a key handled in `on_key`?
- Keys handled in `on_key` that are NOT in the hints (invisible actions)?
- Hints updated when mode/state changes the set of valid keys?

### 11. Help, slot keys and text editing (ADR-0014 contract, ADR-0022 keys)

- Does the tool define `help_text`? If not, flag it — mandatory for all tools.
- Does the tool handle `HELP` / `h` itself? Flag it — `ToolScreen` owns help.
- Are slot keys (`KEY1`…`KEY5`, the number keys 4–8) bound without a matching action-bar label, or vice versa? Flag it — build both from one list (`_slot_actions()`). `"F2"`-style bindings are dead code: flag them.
- Does a slot key delete saved data (files, remotes, tags) without confirmation? Flag it — a single bare key triggers it.
- Does the tool host a `StringEditor`/`TextInput` without `is_text_editing()`? Flag it — typed f/x/z/c, 4–8 and h would be remapped.
- Does `help_text` name keys as `KEY1`–`KEY5` or `F2`? Flag it — use the printed key (`4`, `TAB`, `ESC`).

---

## Output Format

Report findings in this structure:

```
## [SEVERITY] Short title
File: tools/category/tool.py:LINE
Description: what is wrong
Impact: what breaks or is missing
Fix: concrete suggestion
```

End with a summary table:

| # | Severity | Title | Line |
|---|----------|-------|------|
| 1 | BUG | Worker started twice on rapid OK | 112 |
| 2 | RISK | _scroll not clamped after clear | 402 |
| 3 | DEAD | _render_legacy() never called | 87 |

If no issues found in a section, write "✓ OK" for that section.

---

## Common Patterns Found in flint Tools

| Pattern | Where to look | Typical bug |
|---------|---------------|-------------|
| `_set` / `_get` helpers | `cctv_scanner.py` | `_set(stop=True)` vs direct `self._stop = True` — mixing both breaks atomicity |
| Stop flag in nested loops | Port-scan inner loop | Only outer loop checks `_stop`; inner loop (per-port) runs to completion |
| Credential loop short-circuits | Cred testing | `break` after first 200 missing — tries all creds even after success |
| `_param_screen` is None guard | `wifi_deauth.py` | `_build_argv` returns `[]` silently when called before config; no error shown |
| Pickle for model storage | `anomaly_detector.py` | `pickle.loads` on untrusted HAL storage — acceptable inside trusted device; flag if storage is network-backed |
| `os.makedirs` outside HAL | `probe_scan.py` | Direct filesystem access; should use `ctx.hal.storage_*` for portability |
| `_refresh_table` called from worker | `probe_scan.py` | `ScrollableTable.rows` written from worker thread without lock — check if table itself is thread-safe |
