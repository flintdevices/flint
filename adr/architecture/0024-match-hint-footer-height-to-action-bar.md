# ADR-0024

Title: Match the text-hint footer's total height to the positional action bar
Status: Accepted
Category: Architecture
Tags: [ui, footer, action-bar, key-hints, design-system]
Keywords: HINT_H, HINT_LINE_H, ACTION_BAR_H, render_key_hints, render_action_bar, footer height
Summary: HINT_H (the "OK/ESC" text-hint footer) is raised from 17px to 28px so it equals ACTION_BAR_H (ADR-0023). Both constants now derive independently from a shared base (HINT_LINE_H) instead of ACTION_BAR_H being defined as HINT_H + 11, so neither footer's height depends on the other's.
Related: ADR-0022, ADR-0023, ADR-0020
Date: 2026-11-30

---

## Context

ADR-0023 grew the positional action bar (`ACTION_BAR_H`, number-row footer) from `HINT_H + 3` to `HINT_H + 11` (28px), explicitly leaving the text-hint footer (`HINT_H`, "OK/ESC" footer) unchanged at 17px: "this decision does not change that footer's height." That left the two footer kinds at visibly different heights — switching between a tool that shows the action bar and one that only shows text hints changed the screen's visual weight at the bottom, and any screen that could show either (`ListMenuScreen`, `FileBrowserScreen`, `FormScreenBase`) would resize its content area when it switched modes.

The user asked for both footer formats to occupy the same total screen height.

## Decision

1. `pixie/key_hints.py` exports a new `HINT_LINE_H` — the one-line button height previously computed as the private `_HINT_H` (`text_row_height(TEXT_SIZE["xs"], pad=HINT_PAD)`, ADR-0020). The public `HINT_H` (consumed as the footer's content-area reservation by ~45 files) becomes `HINT_LINE_H + 11`, matching `ACTION_BAR_H`'s total (28px). `render_key_hints`'s button box now fills the full `HINT_H` band instead of the old, shorter `_HINT_H`.
2. `pixie/action_bar.py` imports `HINT_LINE_H` instead of `HINT_H` and keeps `ACTION_BAR_H = HINT_LINE_H + 11` — same formula, same 28px value, just no longer expressed in terms of the (now equal) `HINT_H`. This breaks the one-way dependency ADR-0023 created (`ACTION_BAR_H = HINT_H + 11`), which would otherwise have made `ACTION_BAR_H` chase `HINT_H` upward by another 11px instead of converging on it.
3. No other file needed a code change. Every consumer of `HINT_H` already derives its content-bottom boundary from the symbol (that was always its job, unlike `ACTION_BAR_H`'s rollout in ADR-0023, which had to fix ~19 call sites that had drifted onto hardcoded/renamed copies of the old value) — bumping the constant's value automatically reduces every text-hint screen's content area by 11px, consistently.

## Consequences

- Every screen that only ever shows the text-hint footer (~40 tools: wifi, net, system, rf status tools, etc.) loses 11px of content height. Verified with a headless mock-HAL render sweep across 29 representative tools (tables, scroll lists, status screens) — no clipping found; content that was previously computed from `HINT_H` simply reflows into the smaller area, same as it already does when a window is narrower.
- `ListMenuScreen`, `FileBrowserScreen`, `FormScreenBase` needed no further change beyond what ADR-0023 already did for their action-bar branch — their text-hint branch was already deriving from `HINT_H`, which now equals `ACTION_BAR_H` by construction, so both branches reserve identical space and switching footer modes no longer resizes content.
- `tests/test_action_bar.py::test_fits_in_the_standard_footer_reservation` now asserts `ACTION_BAR_H == HINT_H` (previously `== HINT_H + 11`). `pixie/tests/test_depth_system.py::test_hint_h_is_unchanged` pins `HINT_H == 28` (previously 17).
- `pixie/CLAUDE.md`'s footer section is updated to describe the two constants as equal rather than citing ADR-0023's superseded `HINT_H + 3` relationship (which had already gone stale after ADR-0023 itself).

## Alternatives Considered

1. **Shrink `ACTION_BAR_H` down to the old `HINT_H` (17px) instead.** Rejected — reverses ADR-0023's explicit, user-confirmed visual improvement (cramped 14px box) for the sake of symmetry; the user's request was to raise the shorter one, not lower the taller one.
2. **Only equalize height on the three screens that conditionally switch footers, leave the ~40 pure text-hint tools at 17px.** Considered and explicitly offered to the user; declined in favor of a single, app-wide footer height for visual consistency, accepting the uniform 11px content-area cost.
3. **Keep `ACTION_BAR_H = HINT_H + 11` and just raise `HINT_H`'s base.** Rejected as circular — raising `HINT_H` would raise `ACTION_BAR_H` by the same amount, permanently preserving the 11px gap instead of closing it. Decoupling both from a shared `HINT_LINE_H` base was required to make them actually equal.
