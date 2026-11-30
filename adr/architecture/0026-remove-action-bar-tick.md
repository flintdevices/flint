# ADR-0026

Title: Remove the action bar's tick entirely
Status: Accepted
Category: Architecture
Tags: [ui, footer, action-bar, key-hints, design-system]
Keywords: ACTION_BAR_H, HINT_H, HINT_LINE_H, tick, footer height
Summary: The positional action bar's tick (the short vertical line pointing from the slot box down to its physical key) is removed entirely. ACTION_BAR_H/HINT_H drop from 26px to 21px; the 20px slot box (ADR-0023) is unchanged and now sits flush with the screen's bottom edge. Unused slots draw nothing, where they used to show a dimmed tick.
Related: ADR-0022, ADR-0023, ADR-0024, ADR-0025
Date: 2026-11-30

---

## Context

ADR-0025 already shrank the tick to 5px, the floor ADR-0022 had verified on real hardware (3px was invisible). The user asked to go further and cut the shared footer height (still 26px for both the action bar and the text-hint footer, per ADR-0024) by removing the tick altogether, rather than shrinking the 20px box that ADR-0023 deliberately grew.

The tick's original purpose (ADR-0022) was to point from a slot's box down to the physical key below it, in case horizontal alignment alone wasn't a clear enough signal. In practice, each slot box is already centered exactly over its key (`SLOT_CENTERS`), and the box is directly adjacent to the key with nothing drawn between them — removing the tick does not remove the alignment, only the explicit pointer line.

## Decision

- `pixie/action_bar.py`: the tick is removed entirely — no `_TICK_H`/`_TICK_W` constants, no tick drawing code. The slot box's bottom edge (`y1`) is now the screen's last row (`h - 1`) directly, with the box itself unchanged at 20px tall.
- `ACTION_BAR_H` changes from `HINT_LINE_H + 9` to `HINT_LINE_H + 4` (21px total: 20px box + 1px top margin).
- `pixie/key_hints.py`: `HINT_H` changes to match, `HINT_LINE_H + 4` (21px), preserving ADR-0024's invariant that both footer kinds reserve identical space.
- An unused slot (`actions[i]` is `None`) now draws nothing at all. It previously drew a dimmed tick so the key's existence stayed visible even unused; that affordance is gone along with the tick itself.

## Consequences

- Every screen gains back another 5px of content height (both footer kinds shrink together).
- The slot box sits flush with the physical bottom edge/bezel with no gap, rather than floating above a short tick.
- `tests/test_action_bar.py`: `test_tick_is_tall_enough_to_see` and `test_unused_slots_still_draw_a_tick` are replaced by `test_box_reaches_the_screens_bottom_edge` and `test_unused_slots_draw_nothing`, matching the new behavior. `pixie/tests/test_depth_system.py::test_hint_h_is_unchanged` pins `HINT_H == 21` (was 26).
- `docs/design-system.md`'s footer diagram and prose no longer show or describe a tick.
- If the footer needs to shrink further in the future, the only remaining lever is the 20px box itself — which reopens ADR-0023's original trade-off (the visually "cramped" box it fixed), not a free reduction.

## Alternatives Considered

1. **Shrink the box further instead.** Rejected per explicit user direction, consistent with ADR-0025 — the box is the feature that fixed the original "bar looks cramped" complaint.
2. **Keep a minimal 1–2px tick as a visual anchor.** Not requested; the user asked to remove it outright. A future screen reading as ambiguous about the key mapping (e.g., very similar adjacent labels) could motivate reconsidering this, but no such report exists today.
3. **Keep unused slots showing something (e.g., a faint dot) instead of nothing.** Not requested, and out of scope — no report that the mapping is unclear without the tick. Revisit if that feedback comes in.
