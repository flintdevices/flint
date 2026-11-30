# Action bar height increase — design

Date: 2026-11-30
Architecture decision: [ADR-0023](../../../adr/architecture/0023-grow-action-bar-past-padding-budget.md)

## Problem

The positional action bar (`pixie/action_bar.py`, ADR-0022) looks underweight relative to the 170px-tall screen: a 14px-tall slot box with a barely-visible 5px tick. Rendered mockups comparing box height, tick length, slot width, font size, and corner radius (see conversation) confirmed the box height is the lever with the best visual payoff and the least risk.

## Decision (summary — see ADR-0023 for the full architectural reasoning)

`pixie/action_bar.py`:
- `ACTION_BAR_H`: 20 → 28 (box height 14px → 20px)
- `_TICK_H`: 5 → 7
- Slot boxes (fill + outline) drawn with `draw.rounded_rectangle(..., radius=FORM_RADIUS)` instead of `draw.rectangle(...)`, importing `FORM_RADIUS` from `pixie.tokens` (already used by `FormScreenBase` buttons and `ToggleSwitch` — no new token).
- `SLOT_W`, slot centers, `ACTION_BAR_FONT_SIZE` unchanged.

`tests/test_action_bar.py::test_fits_in_the_standard_footer_reservation`: ceiling updated from `HINT_H + 3` to the new `ACTION_BAR_H` value; docstring updated to explain the bar now deliberately reaches into content space on screens that use it.

## Content-bottom fix (the ~19-file part)

Every render path that (a) calls `render_action_bar` and (b) separately computes a content-bottom boundary using `HINT_H` (or a local alias of it) must switch that boundary to be derived from `ACTION_BAR_H`, following the pattern already correct in `tools/system/file_manager.py:355`:

```python
# before (assumes the text-hint footer's height)
content_bottom = h - HINT_H - _PAD_Y

# after (reserves the actual footer that's drawn — the action bar)
content_bottom = h - ACTION_BAR_H - 1
```

Text-hint-only footers (`render_key_hints`, no `KEY1`–`KEY5` binding) are **not** touched — this only applies where `render_action_bar` is the footer actually drawn in that render path.

### Files confirmed needing the fix (mechanical, one expression each)

`pixie/screens/list_menu_screen.py`, `pixie/screens/file_browser_screen.py`, `pixie/screens/form_screen_base.py` (these three pick their footer conditionally — see below), `tools/nfc/nfc.py`, `tools/nfc/nfc_apdu.py`, `tools/wifi/station_scan.py`, `tools/wifi/evil_twin.py`, `tools/wifi/wps_attack.py`, `tools/wifi/eapol_inject.py`, `tools/wifi/karma.py`, `tools/wifi/wifi_manager.py`, `tools/wifi/human_detector.py`, `tools/net/anomaly_detector.py`, `tools/net/cctv_scanner.py`, `tools/rf/subghz.py`, `tools/rf/rf_scan.py`, `tools/rf/nrf24_mousejack.py`, `tools/ir/ir_remote.py`, `tools/lora/lora_radio.py`.

### Conditional-footer screens need extra care

`ListMenuScreen`, `FileBrowserScreen`, and `FormScreenBase` choose between the action bar and the text-hint footer per instance/state. Their content-bottom must depend on which footer is active **that render call**, not a single constant — e.g.:

```python
bottom = h - (ACTION_BAR_H if self.actions else HINT_H) - theme.padding_y
```

(exact variable names differ per file; the implementation plan nails these down file by file).

### Deferred to manual visual check, not blind edits (resolved during implementation)

- `tools/wifi/evil_twin.py` line ~430 (`_render_creds`) and `tools/wifi/multissid_tracker.py`: confirmed by reading — neither draws the action bar in that path (the latter delegates to `ListMenuScreen`, already fixed). No change needed.
- `tools/wifi/wifi_manager.py` line ~170 and `tools/nfc/nfc.py` line ~832: rendered both. The wifi_manager error line really did need the fix (now conditional on `current_view`); the nfc.py write-success line was confirmed safe as rendered.
- `tools/rf/rf_spectrum.py`: no `HINT_H` usage, but rendering it anyway turned up a real clip — both of its screens position the bottom two text lines with fixed, hardcoded-from-top offsets (not derived from the footer at all), which assumed the old bar's height. Fixed by deriving them from `content_bottom = h - ACTION_BAR_H - 1` instead of literals.

### Extra bugs found only by rendering, not by the static audit

- `tools/wifi/human_detector.py`'s radar view drew its status line (`_draw_radar_status`) through a `Canvas`-clipped draw target using an *absolute* screen coordinate; the clip offset was then added a second time, pushing the text under the action bar. Fixed by making the position rect-local. Pre-existing bug, just not visible enough to notice at the old, shorter bar height.
- `tools/wifi/wifi_manager.py`'s `_clamp_ap_scroll` had a hardcoded `rect_h = 131` meant to mirror `_render_networks`'s rect-height formula; left unupdated it would have let the scroll cursor walk rows under the new, taller bar. Recomputed to `119`.

Both were caught by rendering real tool screens with the mock HAL (the same harness `tests/test_*_visuals.py` use), not by grep or by the type checker — reinforcing that the verification plan below is load-bearing, not optional.

## Verification plan

- `make lint && make test` must pass (existing contract tests, plus the updated `test_fits_in_the_standard_footer_reservation`).
- For every "needs the fix" tool, render its affected screen state (mock HAL, headless) to a PNG before/after and confirm no content is clipped by the taller bar — reusing the rendering approach already used to compare bar variants in this conversation. The `ui-review` skill's PNG-rendering approach is the natural fit for the handful of visually complex ones (tables, charts); a quick ad hoc script is enough for simple status-line tools.
- No change to tool behavior, key bindings, or labels — this is layout-only.

## Self-review

- No placeholders; every file in scope comes from the completed audit, not a guess.
- Scope is bounded: layout/rendering only, no HAL/tool-contract changes, no new abstractions beyond reusing the existing `ACTION_BAR_H` and `FORM_RADIUS` constants.
- Ambiguity resolved: "needs-fix" vs "deferred to visual check" is an explicit, enumerated split, not a vague "check everything."
