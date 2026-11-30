# Flipper One compatibility for the 4–8 action slots: design

**Date:** 2026-11-30
**Status:** approved design, pending implementation plan
**Follow-ups:** (opened at implementation time) footer visual unification (`render_action_bar` vs
`pixie/soft_keys.py`'s focus+LEFT/RIGHT mode) for a theoretical third device with no dedicated
slot buttons; confirming Flipper One's real display resolution/pixel format and HAL pin map
(IR/GPS/RF/NFC), currently a 320×170 placeholder inherited from the Cardputer profile.

## Goal

ADR-0022 moved secondary actions from fn+F-keys to the physical number row 4–8, rendered by a
positional 5-slot action bar (`pixie/action_bar.py::render_action_bar`) hard-coded to the
CardputerZero's slot x-centers. 21 tools now use it. That hard-coding is the one thing standing
between today's code and flint's next real hardware target, **Flipper One**, whose physical
controls are:

- a 4-way D-pad (UP/DOWN/LEFT/RIGHT) + center OK + left BACK — same tokens Cardputer already uses;
- **4** buttons under the display, at the same physical x-position as the Cardputer's first 4
  of 5 action keys;
- 1 extra "menu" button with no Cardputer equivalent;
- **no TAB-equivalent key.**

This design makes the existing 21 action-bar tools, and the rest of the key contract, work
unmodified in behavior on Flipper One, changes zero pixels on Cardputer, and explicitly defers
anything that would require guessing at hardware this repo does not yet have a profile for.

## Two findings that shrink the problem

Reading the current code before designing changed the scope:

1. **`FormScreenBase` already works with no TAB key.** `UP`/`DOWN` already move row-by-row focus
   between fields (`pixie/screens/form_screen_base.py:171-178`), and slot 1 (`KEY1`) already
   submits from any field (line 166, the ADR-0022 "key 4 submits from any field" rule). `TAB` there
   is only a shortcut that jumps straight to the button row instead of walking to it — not a
   unique capability. The ~46 form screens (ShellTool YAML forms, `ParamScreen`, the 5 hardware
   settings screens) need **no changes**.
2. **Only one screen depends on `TAB` for an action with no fallback:** `tools/rf/rf_signal_gen.py`
   uses `TAB` to flip focus between its frequency and key-code fields, and `UP`/`DOWN` are
   completely unused there. One alias fixes it.

So the real surface of this change is: board-scoped slot geometry, a slot-count ceiling, a new
input filter, ~21 mechanical call-site updates, and one small on_key fix — not a new focus-model
or a TAB-replacement scheme.

## Architecture

### 1. Slot geometry moves from a pixie-global constant to the board profile

`pixie/action_bar.py` currently hard-codes `SLOT_CENTERS: tuple[int, ...] = (49, 105, 161, 217, 273)`
at module scope. ADR-0022's own consequences section flagged this as provisional: "they belong to
the board profile and capabilities, not to a global pixie constant, once a second board with a
number row exists." That board now exists.

- `render_action_bar(draw, img, actions, *, slot_centers=SLOT_CENTERS, eink=False)` gains a
  `slot_centers` keyword, defaulting to today's tuple so nothing breaks before call sites are
  updated. It draws `min(len(actions), len(slot_centers))` slots — extra actions past the
  available slot count are simply not drawn and not reachable. No per-tool truncation logic.
- `flint.hal.boards.profile.BoardProfile` gains `action_slot_centers: tuple[int, ...]`.
  - Cardputer profile: `(49, 105, 161, 217, 273)` — identical to today's constant, so its render
    output is byte-for-byte unchanged.
  - Flipper One profile: `(49, 105, 161, 217)` — the first four Cardputer centers, matching the
    physical alignment the user confirmed ("mesma posição do CP0").
- `DeviceCapabilities.soft_key_count` already exists (dataclass default `4`), but no board profile
  sets it today — `CARDPUTER_PROFILE` (`flint/hal/boards/cardputer.py`) silently relies on the
  default, which is wrong for its 5 physical slots, simply because nothing reads the field yet.
  This change sets it explicitly: `CARDPUTER_PROFILE` → `5`, Flipper's profile → `4` (matching its
  real button count, so it needs no override of the dataclass default).
- `ctx.capabilities.action_slot_centers` (or the equivalent plumbing through `DeviceCapabilities`)
  becomes the single source every tool reads instead of importing the pixie constant.

Display geometry (320×170) for Flipper stays exactly as the current placeholder. It is **not**
addressed here — flagged explicitly as unconfirmed hardware, per the project's hardware-gap rule,
and left for whoever onboards the real device profile (HAL pins, resolution, pixel format).

### 2. New input filter for Flipper One

`flint/input/flipper_nav_filter.py`, parallel to `flint/input/cardputer_nav_filter.py`:

- D-pad, OK, BACK pass through unchanged (same tokens Cardputer emits today).
- The 4 buttons under the display → `KEY1`–`KEY4`.
- The menu button → `HELP` (reuses the existing ADR-0014/0022 help contract — `ToolScreen`
  already intercepts `HELP` and opens `help_text`/`help_painter`; no new contract needed).
- No `TAB` token is ever emitted by this filter — there is no physical key for it. This is
  intentional per finding (1) above: nothing currently needs it.

Wired into the input pipeline the same way `CardputerNavFilter` is selected today, keyed off
`FLINT_TARGET` / board profile.

### 3. Tool-side migration (21 tools)

Every `render_action_bar(c, img, [...])` call site adds the board's slot centers, sourced from
capabilities already available on `ctx` inside each tool:

```python
render_action_bar(c, img, ["Save", "Delete"], slot_centers=ctx.capabilities.action_slot_centers)
```

No `on_key` bodies change — `KEY1`–`KEY4` behave exactly as they do today; `KEY5`, where a tool
defines it, is simply unreachable on a 4-slot board (finding backed by the ADR's own ordering
rule: slots are assigned left to right by importance, so the one that disappears is already the
tool's least important action).

Mechanical, one import + one kwarg per call site (~30 call sites across the 21 files; some tools
call `render_action_bar` more than once for different states).

### 4. `rf_signal_gen.py` fix

Add `UP`/`DOWN` as an alias for the existing `TAB` toggle between the `freq` and `key` fields.
Both keys stay bound (harmless on Cardputer, required on Flipper). Footer hint text is unchanged
(`TAB` is still shown on devices that have it; no footer change needed since this tool uses
`render_key_hints`, not the action bar).

### 5. Explicitly out of scope, tracked as follow-up issues at implementation time

- **Footer visual unification.** `pixie/soft_keys.py::SoftKeyBar` already implements a second,
  unused rendering mode (focus-highlighted slot, navigated by `LEFT`/`RIGHT`, activated by `OK`)
  for a device with **no** dedicated slot buttons at all. Flipper One does not need it — it has
  real slot buttons. No current consumer exists for that mode. Revisit only if/when a third
  device with zero slot buttons is onboarded; until then, extending or merging it with
  `render_action_bar` is premature complexity.
- **Flipper One display resolution, pixel format, and HAL pin map** (IR/GPS/RF/NFC — all `None`
  in the current stub profile). Unrelated to the footer/input contract; needed before any Flipper
  code reaches real hardware, tracked separately like the rest of the HAL backlog.

## Testing

- `tests/test_action_bar_labels.py` extended to run its label-width check against both
  `slot_centers` configurations (4 and 5), not just the Cardputer tuple.
- New `tests/test_flipper_nav_filter.py`, mirroring the structure of the existing Cardputer input
  filter tests: D-pad/OK/BACK passthrough, 4 buttons → `KEY1`–`KEY4`, menu → `HELP`, and that no
  key ever produces `TAB`.
- `tests/test_capabilities.py` (or board-profile equivalent): assert Flipper's board profile has
  `soft_key_count == 4` and `action_slot_centers` equal to the Cardputer profile's first four
  entries; assert Cardputer's `soft_key_count == 5`.
- New test for `rf_signal_gen.py`: `UP`/`DOWN` toggle focus the same way `TAB` does.
- Full existing suite must stay green with zero behavior change on the Cardputer/emulator path —
  this is a compatibility addition, not a Cardputer refactor.

## Non-goals

- No change to any of the 46 form screens.
- No new focus-tracking abstraction (`FocusRing` or otherwise) for the action bar.
- No invented gesture for a D-pad-only device with no slot buttons — no such device exists in
  this repo today.
