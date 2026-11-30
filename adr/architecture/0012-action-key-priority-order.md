# ADR-0012

Title: Action key priority order for tool screens — OK → BACK → TAB → F1 → F2 → F3 → F4
Status: Superseded by ADR-0022
Category: Architecture
Tags: [ui, input, keys, ux, tools, design-system]
Keywords: key priority, button order, action key, TAB, F1, F2, OK, BACK, soft-key, key hints, footer
Summary: Tool screens must assign actions to keys in strict priority order: OK first, BACK second, TAB third, F1 fourth, F2 fifth, F3 sixth, F4 seventh. No action may claim a lower-priority key if a higher-priority key is available.
Related: ADR-0010
Date: 2026-06-20

---

## Context

Flint tools have historically assigned primary actions (scan, start, toggle) to `TAB` or `KEY1` rather than `OK`, because the Cardputer keyboard makes `TAB` physically convenient. This inconsistency degrades discoverability: a user pressing `OK` on a scan tool finds nothing happens, while `TAB` starts the scan.

With the Flipper One port approaching (ADR-0010) and the introduction of `SoftKeyBar` replacing inline text hints, establishing a canonical key assignment order prevents divergence across tools and ensures the most universally-available key (`OK`) always carries the most important action.

The Cardputer evdev layer exposes `F1`–`F4` via the Fn+digit row. The pygame emulator maps F1–F5 to `KEY1`–`KEY5`. Both paths must accept the same logical token — `on_key` handlers always accept both (`KEY1` and `F1`) for the same slot.

## Decision

**Every tool screen must assign actions to keys in this strict priority order:**

| Priority | Token | Physical source |
|----------|-------|-----------------|
| 1 | `OK` | Enter / web OK button / D-pad OK |
| 2 | `BACK` | Esc / Back button |
| 3 | `TAB` | Tab key / Cardputer Tab |
| 4 | `F1` / `KEY1` | **Help (reserved)** — opens `InfoPanel` via `ToolScreen`; tools must not use F1 for any other purpose |
| 5 | `F2` / `KEY2` | Fn+2 / emulator F2 |
| 6 | `F3` / `KEY3` | Fn+3 / emulator F3 |
| 7 | `F4` / `KEY4` | Fn+4 / emulator F4 |

**Rules:**

1. **No skipping.** A tool may not use `TAB` for an action while `OK` is idle, or use `F2` while `TAB` is unclaimed.
2. **BACK is reserved for exit/cancel.** It may be reused as a secondary stop trigger (e.g. stop a running scan) only when `OK` already handles stop and the action is reversible. It must always be able to exit the screen.
3. **TAB = primary alternate action.** Typical uses: toggle mode, secondary scan, navigate between views. Never the sole path to the primary action if `OK` is unused.
4. **F1/KEY1 onward = secondary/tertiary actions.** Examples: export, clear, detail view. The `on_key` handler must accept both the `Fx` and `KEYx` token for the same action, since the emulator and hardware emit different tokens for the same physical button.
5. **Footer display labels** must use the human-readable token (`TAB`, `F1`, `F2`, etc.) — never `KEY1`…`KEY5` in the visible hint bar.
6. **Maximum 4 footer hints.** Exceeding 320 px causes silent overflow. Choose the 4 most important; omit lower-priority ones from the hint bar even if they are handled.
7. **All tools must be fully operable with `OK` + `BACK` + directional keys alone** (web button baseline). `TAB` and `F1`–`F4` are enhancements.

## Consequences

- Tools currently using `TAB` as the sole trigger for a primary action (scan, start, stop) must be migrated: the action moves to `OK`, and `TAB` may be reassigned to a secondary action or removed.
- The `ui-review` and `ui-implementation` skills must include this priority order in their checklists.
- `on_key` handlers that currently check only `("KEY1", "TAB")` for an action must be audited: if the action should be on `OK`, the `KEY1`/`TAB` bindings are removed or demoted.
- Tools that already use `OK` for selection/navigation and need a separate start trigger may keep `TAB` for that trigger — but must not leave `OK` unbound while `TAB` is bound.

## Alternatives Considered

1. **Keep TAB as primary alternate with no enforced order.** Rejected: produces inconsistent UX — some tools start on OK, others on TAB, no discoverable pattern.
2. **Use a settings flag to remap keys per tool.** Rejected: complexity without benefit; the issue is convention, not hardware.
3. **Reserve TAB exclusively for focus navigation.** Rejected: on a tool screen without focusable fields, TAB as a secondary action shortcut is well-established and expected.
