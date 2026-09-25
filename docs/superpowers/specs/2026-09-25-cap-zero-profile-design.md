# Zero profile + `ctx.profile` wiring — design spec (Sub-project 2 of 3)

- **Date:** 2026-09-25
- **Status:** Draft for review
- **Audience:** flint engineers (reviewers + implementers)
- **Depends on:** none to start; defines the profile fields that Sub-project 1 (Cap-Bus HAL) and Sub-project 3 (HAL re-base) consume.
- **Companion specs:** `2026-09-25-cap-bus-hal-design.md` (SP1), `2026-09-25-cap-hal-rebase-design.md` (SP3).

---

## Scope update (2026-09-25) — DELIVERED as wiring-only

Per flint's non-negotiable "do not add abstractions without a current consumer", SP2 was narrowed to the single part with a consumer today: **wiring `ctx.profile` into `FlintContext`** (goal 1 / §3.1). Delivered in commit `117b0bf` with `tests/test_context_profile.py`.

The other original goals — correcting the Zero pin **values** (§3.2), adding the **cap descriptor fields** (§3.3), and the **settings-form typing fix** (§3.4) — have no consumer until the real HALs are re-based, so they **moved to SP3** and are described there. The sections below are retained as the rationale/record; treat §3.2–§3.4 as SP3 scope.

---

## 1. Background & problem

Three defects in the board-profile / context layer block cap plug-and-play, all independent of the radio drivers:

1. **`ctx.profile` is never set.** `FlintContext` has no `profile` field and `build_context()` never provides one (`flint/main.py`). `HwSettingsBase._onboard_pins()` reads `getattr(ctx, "profile", None)` → always `None`, so **"Onboard" never appears** in any hardware settings screen on device. Users cannot select the onboard cap at all.
2. **Wrong pin values.** `CARDPUTER_PROFILE` (`flint/hal/boards/cardputer.py`) is pinned for the **Cardputer-Adv** column (e.g. `RfPins(spi_bus=0, spi_dev=0, cs_pin=5, sw0_pin=3, g0_pin=4)`), where `spi_dev=0` is the **display**. The decision taken is `cardputer` profile **== Zero**.
3. **Pin dataclasses lack cap concepts.** `RfPins` / `NfcPins` / `LoraPins` only model `spi_bus`/`spi_dev`/CS-style GPIOs. The caps additionally need: per-chip SPI device index + mode, a power-enable strategy selector, an optional overlay descriptor, an EXT5V flag, and (LoRa) an I2C bus/addr for the PI4IOE antenna switch — the fields SP1's components and SP3's HALs consume.

## 2. Goals / non-goals

### Goals
1. Add a `profile` field to `FlintContext` and populate it in `build_context()` via `select_board(FLINT_TARGET)`, so `ctx.profile` is the same `BoardProfile` that `assembly.build_real_subhals()` already receives.
2. Correct `CARDPUTER_PROFILE` to **Zero** values, sourced from the 2026-09-25 survey (SP1 Appendix A) and vendor code.
3. Extend `RfPins` / `NfcPins` / `LoraPins` (or add a cap descriptor field) with the fields SP1/SP3 need — see §3.3.
4. Keep the "Onboard" hardware-settings flow working with the richer pin dataclasses (the settings form reads their field shape).

### Non-goals
- Any real HAL behaviour, overlay loading, or power enabling (SP1 builds the primitives, SP3 wires them).
- Cardputer-Adv / P4 profiles.
- Emulator/flipperone hardware — their pin fields stay `None`/mock.

## 3. Design

### 3.1 `ctx.profile` wiring
- Add `profile: "BoardProfile | None" = None` to the `FlintContext` dataclass (`flint/core/context.py`), typed under `TYPE_CHECKING`.
- In `build_context()` (`flint/main.py`): `from flint.hal.boards import select_board; profile = select_board(FLINT_TARGET)` and pass it to `FlintContext(...)`. Guard `ValueError` (unknown target) → `profile=None`, matching the current mock-fallback tolerance.
- No other layer changes: `HwSettingsBase` already consumes `ctx.profile`; once set, "Onboard" appears and shows the onboard pins.

### 3.2 Zero pin values (from survey + vendor code)
Populate `CARDPUTER_PROFILE` with the confirmed Zero facts:
- **CC1101 (RF):** `/dev/spidev0.1`, SPI mode 0, 500 kHz, kernel CS; `GDO0 = gpiochip0 line 15`, `RF_SW0 = line 14`.
- **ST25R3916 (NFC):** `/dev/spidev0.2`, SPI mode 1, kernel CS2 = GPIO22; `IRQ = line 23` (confirm vendor default vs image); needs the `spi0-spidev2-gpio22` overlay.
- **SX1262 (LoRa):** `/dev/spidev0.1`, SPI mode 0; `IRQ/DIO1 = 23`, `RST = 26`, `BUSY = 22`; PI4IOE5V6408 on `/dev/i2c-1`, addr `0x43`.
- **Power:** CC1101/NFC use GPIO26 POWER_EN + EXT5V; LoRa uses EXT5V + PI4IOE. `GPIO26` is cap-specific (POWER_EN vs SX1262 RST).

### 3.3 Extended pin/descriptor fields
Add the fields SP1/SP3 consume. Keep them as explicit dataclass fields (frozen), populated per board; `None`/default for boards without the cap. Proposed additions:
- Common: `spi_dev` (already exists; set to the correct index — CC1101/LoRa=1, NFC=2), `spi_mode: int`, `spi_speed_hz: int`.
- `power_strategy: str` — one of `"cc1101_nfc"` / `"lora"` / `"ext5v_only"` (selects SP1's `CapPowerStrategy`).
- `overlay: CapOverlay | None` — the SP1 descriptor (name/dtbo_path/dir); `None` when no overlay is needed (CC1101, LoRa).
- `ext5v: bool` — whether EXT5V must be enabled.
- LoRa-only: `i2c_bus`/`i2c_addr` for PI4IOE (already partially modelled — reconcile the existing `LoraPins.i2c_bus`).

The `CapOverlay` type is defined in SP1 (`flint/hal/real/cap_spi.py`); the profile references it. To avoid a profile→real-HAL import cycle, define the descriptor dataclass in a neutral module (e.g. `flint/hal/boards/profile.py` or a small `flint/hal/cap_descriptor.py`) that both the profile and SP1 import.

### 3.4 Keep the "Onboard" settings form working
`HwSettingsBase._build_rows()` currently renders **every** pin field as an `int` row when source = External, and as `readonly` when Onboard. Adding non-int fields (e.g. `spi_mode` int is fine, but `overlay`/`power_strategy` are not user-editable pins) means:
- Restrict the **External** editable set to the numeric pin fields; render descriptor/strategy fields as `readonly` (or exclude them from the form).
- The **Onboard** readonly display already stringifies each field via `getattr` — safe for the new fields.
- This is the one place hardware detail legitimately surfaces in the UI; keep it read-only-friendly and typed, not free-form int.

## 4. Testing
- Emulator/mock (no hardware). `FLINT_MOCK_HAL=1`.
- `ctx.profile` is set for `FLINT_TARGET=cardputer`; `None` for an unknown target.
- Onboard becomes available in `HwSettingsBase` when the profile has the relevant pins; the readonly rows show the Zero values.
- New profile fields are present and typed; `_build_rows` handles them without raising (regression against SP1's crash-class: exercise `is_text_editing` + nav on the settings screen through `ToolScreen`).
- `make lint && make test` green.

## 5. Risks / open items
- **Settings form typing:** adding non-pin fields to the dataclasses risks the External form rendering nonsensical int rows for them. Mitigation in §3.4 (restrict editable set). Must be covered by a test.
- **Two profile sources:** `assembly.build_real_subhals()` gets the profile from `get_hal()`'s own path, while `ctx.profile` is set in `build_context()`. Confirm both resolve to the same `select_board(FLINT_TARGET)` so the settings UI and the wired HAL never disagree.
- **`i2c_bus` reconciliation:** `LoraPins.i2c_bus` currently exists (`None`); align it with `/dev/i2c-1` + addr `0x43` from the survey.

## 6. Execution mapping
`port-to-flint` is HAL-oriented; SP2 is profile/context and mostly emulator-testable. Sequence: add `FlintContext.profile` + `build_context` wiring (RED test that `ctx.profile` is set) → correct Zero values → extend pin dataclasses → fix the settings form typing → green `make lint && make test`. SP2 can land before SP1 since it introduces no hardware access (the new descriptor fields are inert data until SP3 consumes them).
