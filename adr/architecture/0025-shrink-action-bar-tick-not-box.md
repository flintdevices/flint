# ADR-0025

Title: Shrink the shared footer height by trimming the action bar's tick, not its box
Status: Accepted
Category: Architecture
Tags: [ui, footer, action-bar, key-hints, design-system]
Keywords: ACTION_BAR_H, HINT_H, HINT_LINE_H, tick, footer height
Summary: ACTION_BAR_H/HINT_H drop from 28px to 26px by shrinking the action bar's tick from 7px to 5px — the device-verified minimum (ADR-0022: 3px was invisible on a real panel) — while keeping the 20px slot box ADR-0023 grew. The two constants stay equal (ADR-0024).
Related: ADR-0022, ADR-0023, ADR-0024
Date: 2026-11-30

---

## Context

After ADR-0024 made `HINT_H` and `ACTION_BAR_H` equal at 28px, the user judged the shared footer height too tall in both modes. Since the two must stay equal, reducing it means reducing whatever `ACTION_BAR_H` is built from: the 20px slot box (ADR-0023's deliberate, user-approved visual improvement over the original 14px) or the tick that points down to the physical key.

The user specifically asked to shrink the tick, not the box — the box height is the feature that fixed the original "underused screen space" complaint; the tick is only a pointer.

## Decision

- `pixie/action_bar.py`: `_TICK_H` drops from 7px to 5px. `ACTION_BAR_H` changes from `HINT_LINE_H + 11` to `HINT_LINE_H + 9` (26px), keeping the 20px box (`ACTION_BAR_H - _TICK_H - _BOX_TOP_MARGIN`) unchanged.
- `pixie/key_hints.py`: `HINT_H` changes from `HINT_LINE_H + 11` to `HINT_LINE_H + 9` (26px), preserving ADR-0024's invariant that the two footer kinds reserve identical space.
- 5px is treated as a floor, not a starting point for further trims: ADR-0022 found a 3px tick invisible on a real CardputerZero panel and fixed it at 5px. Going lower would silently reintroduce that already-fixed bug.

## Consequences

- Every screen gains back 2px of content height (both footer kinds shrink together, so the ADR-0024 property — switching footer kinds never resizes content — holds).
- `tests/test_action_bar.py::test_tick_is_tall_enough_to_see` now checks for a 5px tick (was 7px). `pixie/tests/test_depth_system.py::test_hint_h_is_unchanged` pins `HINT_H == 26` (was 28).
- If a shorter total footer is wanted again later, the box (not the tick) is the only remaining lever — and that reopens ADR-0023's trade-off (a visually thinner box) rather than a free reduction.

## Alternatives Considered

1. **Shrink the box instead of the tick.** Rejected per explicit user direction — would undo ADR-0023's fix for the original "bar looks cramped" complaint.
2. **Shrink the tick below 5px.** Rejected — ADR-0022 already found 3px invisible on real hardware; nothing has changed about the panel since.
3. **Leave the total height at 28px.** Rejected — the user judged it too tall in both modes after seeing ADR-0024's result.
