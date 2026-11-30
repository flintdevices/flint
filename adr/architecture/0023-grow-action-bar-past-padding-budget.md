# ADR-0023

Title: Grow the positional action bar past the footer padding budget
Status: Accepted
Category: Architecture
Tags: [ui, footer, action-bar, design-system]
Keywords: ActionBar, ACTION_BAR_H, HINT_H, footer reserve, content-bottom, padding budget, FORM_RADIUS
Summary: ACTION_BAR_H grows from HINT_H+3 (box 14px) to HINT_H+11 (box 20px, tick 7px, rounded corners), reopening the trade-off ADR-0022 explicitly rejected for the vendor 22×22 icon footer. ~19 render-path call sites across pixie screens and tools must stop deriving their content-bottom boundary from HINT_H and derive it from ACTION_BAR_H instead, following the pattern already used in tools/system/file_manager.py.
Related: ADR-0022, ADR-0020
Date: 2026-11-30

---

## Context

The action bar (`pixie/action_bar.py`, ADR-0022) looked visually thin relative to the 170px-tall CardputerZero display — a user comparison of rendered mockups confirmed the slot boxes felt cramped and the screen's bottom real estate was underused.

ADR-0022 fixed `ACTION_BAR_H = HINT_H + 3`, deliberately keeping the bar inside the screens' existing 4px bottom padding (`content_bottom = h - HINT_H - padding_y`), with 1px left as an explicit safety gap. That ADR considered and **rejected** the vendor's 22×22 icon footer specifically because it "would take about 9px of content height from every screen." `tests/test_action_bar.py::test_fits_in_the_standard_footer_reservation` encodes the resulting ceiling (`HINT_H < ACTION_BAR_H <= HINT_H + 3`) as a CI-enforced invariant.

A side-by-side render comparison (box height, tick length, slot width, font size, corner radius) showed:
- Growing the box height is the lever with the most visual payoff and the least risk (no label truncation, no slot-overlap).
- Growing the font to the 12px body size truncates "Delete" even with wider slots — rejected.
- Widening slots past 56px (the fixed 56px center-to-center pitch) makes neighboring slots overlap by construction — rejected, would break `test_slots_never_overlap_and_stay_on_screen`.
- Rounded corners (`FORM_RADIUS = 3`, already used by `FormScreenBase` buttons and `ToggleSwitch`) read as a "finished" / on-brand touch at no geometry cost.

Reaching the agreed box height (20px, matching ADR-0022's original vendor-icon-footer cost in order of magnitude) requires `ACTION_BAR_H = 28`, which exceeds the padding budget by 7px. An audit of every `render_action_bar` call site found that `tools/system/file_manager.py` already reserves its content area correctly (`h - top - ACTION_BAR_H - 1`), but ~19 other call sites across pixie screens and tools instead hardcode `h - HINT_H - padding_y` (or a locally renamed equivalent) in the same render path that draws the action bar — a latent inconsistency that was harmless while `ACTION_BAR_H` stayed inside the padding, and becomes a real overlap risk once it doesn't.

## Decision

1. **New action bar geometry** (`pixie/action_bar.py`):
   - `ACTION_BAR_H`: `HINT_H + 3` → `HINT_H + 11` (28px at the current 12px `xs` token) — box height 14px → 20px.
   - `_TICK_H`: 5px → 7px.
   - Slot boxes gain rounded corners at `FORM_RADIUS` (3px), reusing the token already shared by `FormScreenBase` and `ToggleSwitch` instead of inventing a new radius constant.
   - `SLOT_W` (52px), slot centers, and `ACTION_BAR_FONT_SIZE` (10px) are unchanged — the mockup comparison showed both levers cause real regressions (overlap, truncation) for no visual gain proportional to the risk.

2. **`test_fits_in_the_standard_footer_reservation` ceiling raises** from `HINT_H + 3` to the new fixed value, and its docstring is updated to explain the bar now intentionally extends into content space on screens using it, not just into the padding.

3. **Every render path that draws the positional action bar and separately computes a content-bottom boundary must derive that boundary from `ACTION_BAR_H`**, mirroring `tools/system/file_manager.py:355` (`h - top - ACTION_BAR_H - 1`), instead of `h - HINT_H - padding_y` or a locally renamed copy of it. Paths that only ever draw the text-hint footer (`render_key_hints`) keep using `HINT_H` — this decision does not change that footer's height or any screen that never binds a `KEY1`–`KEY5` slot.

4. **Screens whose footer mode is conditional per instance/state** (`ListMenuScreen`, `FileBrowserScreen`, `FormScreenBase` — action bar when slot actions exist, text-hint footer otherwise) compute their content-bottom from whichever footer is actually active that frame, not a single static constant. Content area shrinks slightly when the action bar mode is active and stays as-is in text-hint mode.

Audited call sites (read-only pass, 2026-11-30):

| Needs the `ACTION_BAR_H` fix | Already correct | Needs a closer look before editing |
|---|---|---|
| `pixie/screens/list_menu_screen.py`, `pixie/screens/file_browser_screen.py`, `pixie/screens/form_screen_base.py`, `tools/nfc/nfc.py` (`_render_saved`, saved-msg footer), `tools/nfc/nfc_apdu.py`, `tools/wifi/station_scan.py`, `tools/wifi/evil_twin.py` (line 362), `tools/wifi/wps_attack.py`, `tools/wifi/eapol_inject.py`, `tools/wifi/karma.py`, `tools/wifi/wifi_manager.py` (line 280), `tools/wifi/human_detector.py`, `tools/net/anomaly_detector.py`, `tools/net/cctv_scanner.py`, `tools/rf/subghz.py`, `tools/rf/rf_scan.py`, `tools/rf/nrf24_mousejack.py`, `tools/ir/ir_remote.py`, `tools/lora/lora_radio.py` | `tools/system/file_manager.py` (reference implementation) | `tools/wifi/evil_twin.py` (line 430, different method), `tools/wifi/probe_scan.py`, `tools/wifi/multissid_tracker.py` (both define a `_FOOTER_H = HINT_H` alias but weren't traced through a paired content-bottom calc), `tools/rf/rf_spectrum.py` (no `HINT_H` usage found — spot-check visually), `tools/wifi/wifi_manager.py` line 170 and `tools/nfc/nfc.py` line 832 (single status lines / content that stops well above the footer regardless — low risk, verify visually rather than edit blindly) |

## Consequences

- This is a visual, not functional, regression surface: every touched tool needs a render/screenshot check (one row too many, or a scrollbar end position one row off, would clip into the taller bar) rather than a logic test. `make test` catches crashes and off-by-one row counts where tests assert them; it does not catch a visually clipped last row by itself.
- `FileBrowserScreen`, `ListMenuScreen`, and `FormScreenBase` need their content-bottom made conditional on the active footer, which is a slightly more invasive change than the one-line swaps in the tool files.
- `tests/test_action_bar_labels.py`'s 48px label budget is unaffected — slot width and font are unchanged.
- `docs/design-system.md` and this project's `ui-review` / `ui-implementation` skill checklists should eventually mention that a screen using the action bar reserves `ACTION_BAR_H`, not `HINT_H`, for its content area — follow-up documentation task, not blocking this ADR.
- The three "needs a closer look" tools/lines above are deferred to manual visual verification during implementation rather than blind edits, since the audit could not confirm they pair with a `render_action_bar` call in the same method.

## Alternatives Considered

1. **Stay inside the existing padding budget (ADR-0022's original ceiling).** Zero risk, zero files touched outside `pixie/action_bar.py`, but the test invariant already sits at its max (`ACTION_BAR_H == HINT_H + 3` today) — there is no spare pixel to claim, so this option is a purely cosmetic change (rounded corners only), not a size increase. Rejected because the user explicitly wants a perceptible size change, not just a finish change.
2. **Adopt the vendor's 22×22 icon footer.** Already rejected by ADR-0022 for the same content-height cost this ADR now accepts in a different form; revisiting icons is a separate, larger design discussion (icon set, per-tool icon selection) out of scope here.
3. **Grow font size and/or slot width instead of box height.** Rejected per the mockup comparison: 12px font truncates existing labels ("Delete" → "Del…") even with wider slots, and any `SLOT_W` above 56px overlaps neighboring slots given the fixed 56px center pitch, violating `test_slots_never_overlap_and_stay_on_screen`.
