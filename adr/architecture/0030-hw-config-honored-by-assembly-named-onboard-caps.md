# ADR-0030

Title: HAL assembly honors hw_config.json for RF/NFC/LoRa/GPS; "onboard" is the board's named cap, not literal silicon
Status: Accepted
Category: Architecture
Tags: [hal, hw-config, settings-ui, cardputer-zero, board-profile]
Keywords: HwConfigStore, HwSettingsBase, BoardProfile, Cap CC1101, Cap LoRa-1262, onboard, external, custom, default_for_profile, load_or_default, assembly.py
Summary: IR/NFC/RF/LoRa/GPS settings screens previously saved a source+pins choice that assembly.py ignored for RF/NFC/LoRa (always trusting the board profile) and ignored the GPIO fields for IR. assembly.py now resolves real-vs-mock and which pins to use from hw_config.json for all five slots. "Onboard" is relabeled per category to the board's actual named cap ("Cap CC1101", "Cap LoRa-1262"), and a fresh install now defaults every slot with a board pinmap to that cap instead of silently falling back to mocks.
Related: ADR-0001, ADR-0007, ADR-0028
Date: 2026-12-03

---

## Context

`tools/{ir,nfc,rf,lora,gps}/*_settings.py` all share `HwSettingsBase` + `HwConfigStore`
(`flint/ui/hw_settings_base.py`, `flint/core/hw_config.py`), which let a user pick a
hardware source — Onboard / External / None — and, for External, type in GPIO/bus
numbers, persisted to `~/.flint/hw_config.json`.

An audit of `flint/hal/assembly.py::build_real_subhals()` found this UI was only
partially connected to the HAL it configures:

- **RF, NFC, LoRa**: the real-vs-mock decision and the pins passed to
  `RealRfHAL`/`RealNfcHAL`/`RealLoraHAL` came **exclusively** from
  `profile.rf_pins`/`nfc_pins`/`lora_pins` (the board's hardcoded pinmap in
  `flint/hal/boards/cardputer.py`). `hw_cfg.rf`/`nfc`/`lora` were never read.
  Picking "None" in these three settings screens had **no effect** — the real HAL
  still activated whenever the board profile had a pinmap. Typing GPIO numbers
  under "External" was equally inert.
- **GPS**: closer, but its "none" branch still fell through to
  `profile.gps_pins` instead of `None`, so explicitly disabling GPS didn't work either.
- **IR**: the only slot where the chosen *source* (onboard/external/none) actually
  decided real-vs-mock HAL — but the GPIO numbers entered under "External" were
  still discarded: `RealIrHAL()` is constructed with no pin arguments at all. The
  IR TX/RX GPIO is fixed by a device-tree overlay applied at boot
  (`dtoverlay=pwm-ir-tx,gpio_pin=12`, …); the kernel LIRC driver resolves `/dev/lircN`
  by capability (`LIRC_GET_FEATURES`), not by a number flint passes it at runtime.
  There is no verified way to re-point this from user space without touching the
  boot overlay, which is out of scope here — see Consequences.
- **First-run defaults**: no `hw_config.json` is ever written during install, so a
  fresh CardputerZero loads `HwConfig()` — every slot `source="none"`. In practice
  this meant the onboard IR silently fell back to `MockIrHAL` (nothing transmits)
  until a user manually opened IR Settings, while RF/NFC/LoRa activated real
  hardware regardless of any setting (the bug above), making "None" on those three
  screens misleading.
- Separately, the "Onboard" label was generic and inaccurate for CardputerZero:
  RF and NFC are both served by the Cap CC1101(+NFC) add-on module; LoRa and GPS
  are both served by the Cap LoRa-1262 add-on module. Neither is literally
  soldered onto the mainboard the way IR is. Calling both "Onboard" obscured which
  physical cap a user needs to have plugged in.

## Decision

1. **`flint/hal/assembly.py` now honors `hw_config.json` for all five slots**
   (IR, GPS, RF, NFC, LoRa), not just IR/GPS. A new helper, `_resolve_pins(slot,
   pins_cls, board_pins)`, encodes one rule for all four pinned categories
   (GPS/RF/NFC/LoRa; IR stays HAL-constructor-only, see below):
   - `source == "none"` → `None` (explicit opt-out → mock, even if the board
     profile has a pinmap).
   - `source == "onboard"` → the board's own pinmap (`profile.*_pins`).
   - `source == "external"` (UI label "Custom") with typed pins → the board's
     non-editable transport descriptor (`spi_mode`, `spi_speed_hz`,
     `power_strategy`, `overlay`, `ext5v`, …) with the user's typed GPIO/bus
     numbers overlaid on top, reconstructed as the category's `*Pins` dataclass.
     An incomplete/invalid Custom form falls back to mock with a warning
     instead of raising.
   - Anything else → `None` (mock fallback).

2. **"Onboard" is relabeled per category to the board's actual cap name.**
   `HwSettingsBase` gains a class attribute `onboard_label` (default
   `"Onboard"`, kept for IR — genuinely on the mainboard). The persisted
   `source` key is unchanged (`"onboard"`/`"external"`/`"none"`); only the
   label shown to the user changes:
   - `tools/nfc/nfc_settings.py`, `tools/rf/rf_settings.py` → `"Cap CC1101"`
   - `tools/lora/lora_settings.py`, `tools/gps/gps_settings.py` → `"Cap LoRa-1262"`
   - The "External" choice is renamed `"Custom"` everywhere (it was never
     literally external — it is a user-typed override of any source, onboard
     cap included).

3. **Pins stay read-only under the named onboard-cap source, in every case.**
   This was already true structurally (`_build_rows()` renders onboard pins as
   `"readonly"` form rows, never `"int"`); this decision keeps and names it as
   an explicit rule, not an accident of the old generic "Onboard" label: only
   "Custom" ever produces an editable GPIO/bus-number row. A user must not be
   able to desync the Cap's known pinmap from what the board actually wires.

4. **First-run defaults are computed from the board profile, not hardcoded
   per-target.** `flint/core/hw_config.py` gains `default_for_profile(profile)`
   (a slot defaults to `"onboard"` when `profile.<slot>_pins is not None`,
   else `"none"`) and `HwConfigStore.load_or_default(profile)` (uses the saved
   file if one exists, else computes the profile default). Both
   `HwSettingsBase.init()`/`_save()` and `build_real_subhals()` call
   `load_or_default`, so the UI and the HAL never disagree about what "not yet
   configured" means. This is board-agnostic by construction — it reads
   whatever `*_pins` the active `BoardProfile` declares, so a future
   Flipper One or RPi profile gets the same correct behavior as soon as it
   declares pins, with no CardputerZero-specific branch anywhere in this path.
   On CardputerZero specifically, this means a fresh install now lands on
   IR = Onboard, RF/NFC = Cap CC1101, LoRa/GPS = Cap LoRa-1262 — all real HAL,
   no manual settings step required.

## Consequences

- RF, NFC, LoRa and GPS settings screens are no longer dead code from the
  HAL's point of view: "None" genuinely forces mock, and "Custom" GPIO/bus
  numbers genuinely reach the real HAL constructor.
- `tests/test_hal_assembly.py` gained `test_build_real_subhals_honors_none_source_even_with_board_pins`
  and `test_build_real_subhals_custom_source_overrides_board_pins`, closing the
  integration-test gap between the settings UI and `build_real_subhals()`
  that let this bug ship unnoticed (prior tests exercised each layer in
  isolation). All `test_hal_assembly.py` / `test_hw_settings.py` tests now
  isolate `~/.flint/hw_config.json` via an autouse fixture, so they no longer
  depend on whichever real file happens to exist on the machine running them
  (a real, until-now-undetected source of flakiness once assembly.py started
  actually reading that file).
- **IR's GPIO fields remain informational only.** `RealIrHAL` has no
  constructor argument for a GPIO number — the kernel's LIRC driver resolves
  the TX/RX device by capability, and the real pin is fixed by a device-tree
  overlay applied at boot. Making the IR GPIO fields truly actionable would
  require generating/validating an overlay at runtime, which is unverified
  hardware behavior out of scope for this change (per project policy: do not
  fill hardware gaps with assumptions). `tools/ir/ir_settings.py`'s
  `help_text` now says this explicitly, so the UI does not imply a control
  that doesn't exist. A future ADR should pick this up if overlay-level
  control is ever wanted.
- A previously-saved `hw_config.json` with all slots `"none"` (as the old
  all-"none" fallback produced) is honored as-is, including for RF/NFC/LoRa —
  which now genuinely mocks them, a behavior change for anyone who had such a
  file before this fix and was unknowingly running real hardware anyway. This
  is a deliberate correction, not a bug: "none" should mean "none".

## Alternatives Considered

- **Make IR GPIO fields reach the HAL by invoking a privileged overlay-loader
  helper at runtime (mirroring `flint-cap-overlay`, ADR-0019 for the NFC SPI
  overlay).** Rejected for this change: unverified on real hardware, and the
  project's own IR/LIRC rules (`flint/hal/CLAUDE.md`) explicitly warn against
  inventing behavior around `/dev/lircN` resolution. Left for IR GPIO fields
  to stay informational; worth a dedicated, hardware-validated ADR later.
- **Keep "Onboard" as a single generic label across all categories.**
  Rejected: on CardputerZero, "onboard" always means a specific plug-in Cap
  module for everything except IR, and a generic label actively hid which
  physical accessory a user needs.
- **Hardcode CardputerZero's intended defaults (`ir=onboard, rf=onboard, …`)
  directly in `packaging/postinst` or `main.py`.** Rejected in favor of
  `default_for_profile()`: computing the default from `BoardProfile.*_pins`
  keeps the rule board-agnostic (any future target with a pinmap gets correct
  defaults for free) instead of adding a second, target-specific place that
  has to be kept in sync with `flint/hal/boards/cardputer.py`.
