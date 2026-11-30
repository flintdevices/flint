# ADR-0022

Title: Number-row action keys (4–8) with a positional footer, replacing fn+F-keys
Status: Accepted
Category: Architecture
Tags: [ui, input, keys, ux, tools, design-system, footer, help]
Keywords: action keys, number row, KEY1, KEY5, F1, F2, fn, footer, ActionBar, key hints, help, h, ESC, TAB, positional, CardputerZero key mapping
Summary: Secondary actions move from fn+1–4 (F1–F4) to the bare number keys 4–8 under the display, emitted as KEY1–KEY5 whenever no text field is being edited. Screens with such actions show a positional 5-slot footer aligned to those keys; other screens keep the text hint footer with physical key names. Help moves from F1 to `h`. Supersedes ADR-0012 and ADR-0014 (help key only).
Related: ADR-0010, ADR-0012, ADR-0014, ADR-0017, ADR-0020
Date: 2026-11-29

---

## Context

Under ADR-0012, every action beyond `OK`, `BACK` and `TAB` is bound to `F1`–`F4`.
On the CardputerZero, those are only reachable as **fn + 1–4**, which takes two
hands. The footer label "F2" also matches nothing printed on the keyboard.
Two side effects followed:

- Tools overloaded `TAB` to avoid fn. Today, Delete is on `TAB` in some tools and
  on `F2` in others (subghz, ir_remote, nfc), and `TAB` also means Save, Scan,
  Mode, Retry and Sort depending on the tool.
- `F1` Help is injected at the **end** of the footer hint list, and
  `render_key_hints` truncates with `hints[:n]`. A tool that passes 4 hints loses
  the Help hint without any warning. Tools work around this by limiting
  themselves to 3 hints.

M5Stack's CardputerZero UI guidance ("Recommended Key Mapping Design") recommends:

- using the **4–8 number keys**, which sit directly below the display, for the
  most frequent actions;
- showing a label at the bottom of the screen above each of those keys, with a
  short vertical line pointing to the key. Recommended icon centers are
  x = 49, 105, 161, 217, 273 and y = 153, with 22×22 icons;
- as an alternative, a text footer listing physical keys and their functions
  (`ESC Cancel  E Edit  TAB Next  OK Confirm`);
- treating F/Z/X/C as arrows outside text input. `CardputerNavFilter` already
  does this.

The same guidance confirms the two top keys: left = **ESC** (hold = HOME), and
right = **TAB** (hold = TALK).

## Decision

### 1. Input: number keys 4–8 become action slots

When the active screen is **not editing text**, the bare digits map as follows:

| Physical key | Token | Slot |
|---|---|---|
| 4 | `KEY1` | 1 (leftmost) |
| 5 | `KEY2` | 2 |
| 6 | `KEY3` | 3 |
| 7 | `KEY4` | 4 |
| 8 | `KEY5` | 5 (rightmost) |

- The remap uses the existing `is_text_editing` predicate, and lives in the same
  input filter as the F/Z/X/C arrow remap.
- That filter runs on **all targets**, including the emulator, so the emulator
  behaves exactly like the device.
- The emulator's pygame `F1`–`F5` → `KEY1`–`KEY5` mapping is removed, so the
  emulator cannot hide a binding that only works with fn.
- `F1`–`F12` (fn + number) are no longer action keys. Tools bind slot tokens
  `KEY1`–`KEY5` only, and must not also accept `"F2"` etc.
  The old aliases would now point at the wrong slot: F2 means slot 2, which is
  key 5.

### 2. Help moves to `h`

- The input filter turns `h` into the `HELP` token (outside text editing), and
  `ToolScreen` intercepts `HELP` to open the `InfoPanel`. This replaces the
  KEY1 interception from ADR-0014. `F1` (fn+1) stays a harmless alias, since it
  is not an action slot. The `help_text` / `help_painter` contract from ADR-0014
  is unchanged.
- Help is indicated by an `h:help` marker next to the module name in the
  status bar, not by a footer slot. `AppShell` reads the screen's optional
  `has_help` property; `set_extra_hints([("F1", "Help")])` injection is removed.
- `h` was chosen over `?` because `?` needs the sym modifier, while `h` is a
  single key.

### 3. Footer: one of two modes per screen, never both

**A. Positional action bar.** Used when the screen binds at least one of
`KEY1`–`KEY5`.

- Five fixed slots centered at x = **49, 105, 161, 217, 273** (logical 320-wide
  canvas). Each slot is **52 px** wide (56 px pitch minus a 4 px gap), so slots
  cannot overlap by construction.
- **Text labels only**, at `TEXT_SIZE["xs"]` (12 px per ADR-0020), with a short
  vertical tick pointing down to the key. A label may be at most **48 px** wide
  — **6 characters** in the device font (JetBrains Mono 12 px is monospace,
  7 px per character). Longer text is clipped with an ellipsis at render time.
- Unused slots draw only a dimmed tick, so the physical mapping stays visible.
- Bar height is the text-footer height (ADR-0020) plus 3 px taken from the
  screens' standard 4 px footer padding, so a 5 px tick to the key fits. The 22×22
  icons from the vendor guidance are **not** adopted now, because they would take
  about 9 px of content height from every screen.
- `OK`, `ESC` and `TAB` are not shown in this mode. `ESC` always exits; `OK`
  acts on the selection.

**B. Text hint footer.** Used when the screen uses only `OK`, `ESC`, `TAB` or
letter keys. This is the existing `render_key_hints`, with these changes:

- labels use the **physical key name**: `ESC` (not `BACK`), `OK`, `TAB`, or the
  letter;
- the limit is 4 hints, now available to the tool because Help no longer takes a
  slot.

### 4. Assignment rules (replaces ADR-0012)

1. `OK` carries the primary action. The rule that every screen must be fully
   operable with `OK` + `ESC` + arrows is **kept**. This is the web and
   Flipper One baseline.
2. `ESC` (`BACK`) always exits or cancels. Holding it returns HOME
   (`LONG_BACK`).
3. `TAB` only moves focus to the next field (forms, multi-field screens). It
   is also Shift on the virtual keyboard and a gameplay key in games. Every
   other action — including Mode, Sort and view toggles — goes to a slot, so
   everything a screen can do is shown over keys 4–8. (Amended 2026-11-30:
   the first version let `TAB` keep mode/view toggles, which users read as
   "some screens still don't use 4–8".)
4. Secondary actions take slots `KEY1` → `KEY5`, left to right, in order of
   importance. No gaps: slot *n+1* is not used while slot *n* is free.
5. A screen has at most 5 slot actions.
6. Labels and key dispatch come from **one** list per screen state (e.g. a
   `_slot_actions()` method returning `(label, action)` pairs), so the label
   over key *n* is always what key *n* does.
7. When the positional bar would hide the primary action (e.g. Start/Stop on a
   capture screen), slot 1 mirrors `OK`.
8. A slot action that deletes saved data (files, remotes, tags) asks for
   confirmation: a single bare key now fires it, where fn+2 used to need two
   hands. Clearing an on-screen log or session counters does not need one.

### 5. Out of scope for this decision

- **Flipper One** has no number row. `SoftKeyBar` in D-pad mode, where LEFT/RIGHT
  choose a slot and OK activates it, stays as is. The footer mode is selected
  from device capabilities.
- `del` as a universal Delete key, and `space` as start/stop, were discussed but
  not decided. They need their own decision.

## Consequences

Found during implementation:

- Until this change `KEY1` never reached a tool (ToolScreen consumed it as
  Help), so about a dozen `key in (KEY1, "TAB")` aliases were dead code. They
  were removed rather than left to fire hidden actions on key 4. One of them
  would have started the web server from a single unlabeled key press.
- subghz, ir_remote, nfc and nfc_apdu host text fields but did not implement
  `is_text_editing()`. On the device, typed f/x/z/c were already turned into
  arrows in their name fields. The new contract test now enforces the predicate.
- Besides the tools listed above, more tools used `TAB` for actions (Rescan,
  Retry, Receive, Clear, Restart, Monitor, Mode, Sort, Detect…): gps_info,
  lora_radio, nfc_apdu, nrf24_mousejack, rf_scan, rf_spectrum, evil_twin, karma,
  wifi_manager, wps_attack, cctv_scanner, eapol_inject, station_scan and
  monitor_mode. They moved to slots; findmy_beacon and tvbgone just lose a
  redundant `TAB` alias of `OK`. `TAB` remains only for field focus
  (rf_signal_gen, forms), Shift on the virtual keyboard, and games.
- On-screen action rows (subghz Send/Save/New/Decode/Rename/Delete, nfc saved
  file Write/Rename/Delete) were picked with ◄ ► + OK. They are now slots on
  the positional bar; OK runs the first (primary) action. `ListMenuScreen`
  gained an optional `actions` footer for list screens with slot actions.
- Forms (`FormScreenBase`: ~32 shell tools, 9 `ParamScreen` tools, 5 hardware
  settings screens) had their submit action only on an on-screen RUN/SAVE row.
  Key 4 now submits from any field and the footer shows it. With a keyboard
  the on-screen button is no longer drawn (it only repeated the footer);
  without one (`has_keyboard=False`) it comes back, because in a form OK
  edits the focused field and the button is the only OK-plus-arrows path. FindMy Beacon's "◄ ► on the MAC row" regenerate
  action became the "New ID" slot.
- The web remote mapped the browser's `1`–`4` to `KEY1`–`KEY4` unconditionally,
  so those digits could not be typed into a text field from the web. It now
  sends raw characters and lets the server-side filter decide, like the device.

- **Every** tool that binds `F2`/`F3`/`KEY2`+ or overloads `TAB` with
  Save/Delete must migrate. Today that is ir_remote, nfc, subghz, file_manager,
  anomaly_detector, human_detector, probe_scan, multissid_tracker and the pixie
  `FileBrowserScreen` (`KEY2`). Tests that send `"F2"` change to the slot token.
- `pixie/keys.py`: the `F1 = "KEY1"` alias is removed. `KEY1` is now slot 1,
  not Help.
- `VirtualKeyboardScreen` uses `F1` for Shift. Since it is a text-input screen,
  digits are characters there, so Shift needs a non-digit binding (for
  example `TAB`).
- A test renders every tool's slot labels and fails if any label is wider than
  48 px. This catches overflow in CI instead of on the device. One label is
  already known to exceed it: "Move here" (50 px) in file_manager.
- A contract test asserts that every screen accepting free-form text reports
  `is_text_editing() == True`. Otherwise digits typed into a field would fire
  actions silently.
- The web remote needs 4–8 buttons that emit `KEY1`–`KEY5`.
- The slot x-centers are physical-alignment values specific to the CardputerZero.
  Per ADR-0017, they belong to the board profile and capabilities, not to a
  global pixie constant, once a second board with a number row exists.
- Docs to update: CLAUDE.md (its 4–8 x-coordinates 180…404 are out of date, and
  the KEY1–5 "working assumption" becomes this decision), the TODO in
  `flint/input/evdev_input.py`, `docs/design-system.md`, `tools/CLAUDE.md`, and
  the `ui-review` / `ui-implementation` skill checklists.
- **Verified on device (2026-11-29, CardputerZero, kernel 6.18, APPLaunch):**
  - bare 4–8 reach evdev as `KEY_4`…`KEY_8` (codes 5–9) with no driver remap,
    and `h` opens Help through the filter;
  - an ESC hold is owned by APPLaunch, which SIGTERMs flint's process group;
    flint exits cleanly through its SIGTERM handler, so nothing fires twice.
    flint's `LONG_BACK` only matters outside APPLaunch;
  - the first 3 px tick was invisible on the panel. The bar now rises 3 px into
    the screens' standard 4 px footer padding (`ACTION_BAR_H = HINT_H + 3`) with
    a 5 px × 2 px tick in a brighter color.

## Alternatives Considered

1. **Bare digits 1–4 mapped to F1–F4.** The number matches the printed F
   labels and the change is smaller, but the keys do not line up with the
   display. This contradicts the vendor guidance, and the footer cannot point
   at its keys.
2. **Per-tool mnemonic letters (S=Save, E=Export, D=Delete).** Rejected: F, Z,
   X and C are already arrows; letters would differ between tools; and there is
   no fixed footer geometry.
3. **Keep fn+F-keys and only fix the Help truncation.** Rejected: it does not
   fix the two-hand problem or the `TAB` overloading it caused.
