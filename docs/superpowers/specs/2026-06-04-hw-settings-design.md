# Hardware Settings — Design Spec

**Date:** 2026-06-04  
**Scope:** IR, GPS, LoRa, NFC, RF category settings screens + shared infrastructure  
**Status:** Approved

---

## Problem

IR tools (e.g., TV-B-Gone) call `ctx.hal.ir_send()` without any user-configurable hardware source. On the Cardputer Zero, IR is onboard; on the RPi3B, there is no onboard IR — any GPIO must be user-defined. The same problem applies to GPS, LoRa, NFC, and RF. There is currently no mechanism for users to declare which physical hardware they are using for each category, and no persistence for that choice.

---

## Goals

1. Let users select the hardware source (Onboard / External) per category.
2. When External is selected, let users configure the GPIO/pin fields for that category.
3. Persist the configuration in `~/.flint/hw_config.json`, separate from `prefs.json`.
4. Make the implementation reusable across all five categories with zero duplication of logic.
5. Wire `hw_config.json` into the HAL factory so the settings have observable effect at runtime.

---

## Non-Goals

- Real IR/GPS HAL implementations (currently mock-pending — the factory wiring will select the correct HAL once real implementations exist).
- Validating that a GPIO number actually exists on the target hardware.

---

## Architecture

### 1. Persistence — `flint/core/hw_config.py`

New module following the `Prefs` / `PrefsStore` pattern.

**`HwSlotConfig`** — config for one hardware category:
```python
@dataclass
class HwSlotConfig:
    source: str        # "onboard" | "external" | "none"
    pins: dict         # free dict str → int | str, mirrors *Pins fields
```

**`HwConfig`** — top-level config:
```python
@dataclass
class HwConfig:
    ir:   HwSlotConfig
    gps:  HwSlotConfig
    lora: HwSlotConfig
    nfc:  HwSlotConfig
    rf:   HwSlotConfig
```

**`HwConfigStore`** — load/save:
- Path: `~/.flint/hw_config.json`
- `load()` → never raises; returns defaults (`source="none"`, `pins={}`) for missing categories.
- `save(config: HwConfig)` → writes atomically.

**JSON shape:**
```json
{
  "ir":   { "source": "onboard", "pins": {} },
  "gps":  { "source": "external", "pins": { "uart_port": "/dev/ttyS0", "uart_baud": 9600 } },
  "lora": { "source": "external", "pins": { "spi_bus": 0, "spi_dev": 0, "nss_pin": 5, "rst_pin": 3, "irq_pin": 4, "busy_pin": 6 } },
  "nfc":  { "source": "none",     "pins": {} },
  "rf":   { "source": "external", "pins": { "spi_bus": 0, "spi_dev": 1, "cs_pin": 8, "sw0_pin": 13, "g0_pin": 15 } }
}
```

The `pins` dict mirrors the fields of the corresponding `*Pins` dataclass. The settings screen derives field names and types directly from the dataclass — no hardcoding in UI code.

---

### 2. BoardProfile extensions — `flint/hal/boards/profile.py`

Two new `*Pins` dataclasses:

```python
@dataclass(frozen=True)
class IrPins:
    tx_gpio: int
    rx_gpio: int | None = None   # receiver is optional

@dataclass(frozen=True)
class GpsPins:
    uart_port: str
    uart_baud: int = 9600
```

**`LoraPins` is also modified** — `gps_port` and `gps_baud` are removed from it and replaced by `GpsPins`:

```python
@dataclass(frozen=True)
class LoraPins:
    spi_bus:  int
    spi_dev:  int
    nss_pin:  int
    rst_pin:  int
    irq_pin:  int
    busy_pin: int
    i2c_bus:  int    # PI4IOE I/O expander controlling SX1262 — not GPS
    # gps_port and gps_baud removed; GPS is now a separate GpsPins slot
```

The GPS UART fields that were on `LoraPins` (`gps_port`, `gps_baud`) move to `GpsPins` and become a standalone `gps_pins` slot on `BoardProfile`. The `RealLoraHAL` currently reads `self._pins.gps_port` / `self._pins.gps_baud` — this must be updated to receive `gps_pins` separately (passed at construction time or via the HAL context).

`BoardProfile` gains two new fields and loses the GPS fields from `LoraPins`:
```python
ir_pins:  IrPins  | None   # None = no onboard IR
gps_pins: GpsPins | None   # None = no onboard GPS
```

**Cardputer:** `ir_pins = None` for now — onboard IR GPIO not yet confirmed. Will be filled when confirmed from hardware schematics. `gps_pins = GpsPins(uart_port="/dev/ttyS1", uart_baud=115200)` — moved from `LoraPins`.  
**RPi3B:** `ir_pins = None`, `gps_pins = None` — no onboard hardware.

The settings screen reads the current `BoardProfile` to determine whether "Onboard" is a valid option: if the `*Pins` field for the category is `None`, the option is hidden.

---

### 3. Shared base — `flint/ui/hw_settings_base.py`

`HwSettingsBase` is a base class (not itself a `@flint_tool`) that implements the full flint tool contract: `init`, `deinit`, `render`, `on_key`. Subclasses only declare class-level attributes — no method overrides needed.

**Subclass contract:**
```python
class IrSettings(HwSettingsBase):
    id = "ir_settings"
    name = "Settings"
    category = "IR"
    hw_category = "ir"             # key in HwConfig / hw_config.json
    pins_class = IrPins            # dataclass whose fields drive the pin form
    board_pins_attr = "ir_pins"    # attribute name on BoardProfile; None → no onboard option
```

**Screens / states inside the base:**
- `source_select` — shows SelectField with available sources (Onboard always shown as disabled if `board_pins_attr` resolves to `None`; or hidden entirely — see UX note below).
- `pin_form` — shown only when `source == "external"`; lists all fields of `pins_class` with scroll; each field is a numeric/string editor.
- `onboard_info` — shown when `source == "onboard"`; read-only display of the onboard pin values from `BoardProfile` (for reference).

**UX note on "Onboard" availability:**  
When the current board has no onboard hardware for a category (e.g., RPi3B IR), the "Onboard" option is **not shown** in the SelectField — available choices are only `["External", "None"]`. This follows the user's requirement: unknown/no-onboard boards always fall back to External or None.

**Scroll:**  
When `source == "external"` and `pins_class` has more fields than fit in the content area, a vertical scroll indicator (`▲`/`▼`) is shown. Focus moves through fields with UP/DOWN; fields outside the visible window scroll into view.

**Navigation:**
| Key | Action |
|-----|--------|
| UP / DOWN | Move focus between fields |
| LEFT / RIGHT | Change value (source selector or numeric field ±1) |
| OK | Save and return (when on Save button) or confirm field edit |
| BACK | Discard changes and return |

---

### 4. Five tool files

Each is a thin subclass, only declares the class-level config:

| File | `hw_category` | `pins_class` | `board_pins_attr` |
|------|--------------|--------------|-------------------|
| `tools/ir/ir_settings.py` | `"ir"` | `IrPins` | `"ir_pins"` |
| `tools/gps/gps_settings.py` | `"gps"` | `GpsPins` | `"gps_pins"` |
| `tools/lora/lora_settings.py` | `"lora"` | `LoraPins` | `"lora_pins"` |
| `tools/nfc/nfc_settings.py` | `"nfc"` | `NfcPins` | `"nfc_pins"` |
| `tools/rf/rf_settings.py` | `"rf"` | `RfPins` | `"rf_pins"` |

---

### 5. Screen layout

```
┌─────────────────────────────────────────┐
│ IR  SETTINGS                  [ONBOARD] │  ← header 18px + badge
├─────────────────────────────────────────┤
│ Source   [ Onboard        ◄ ► ]         │  ← SelectField (source)
│ ─────────────────────────────────────── │
│                                         │
│  (when source = Onboard)                │
│  tx_gpio   12   (read-only)             │
│  rx_gpio   —                            │
│                                         │
│  (when source = External)               │
│  tx_gpio  [ 17 ]   ◄ focusable ►       │
│  rx_gpio  [ 18 ]                        │
│                                   ▼     │  ← scroll indicator
├─────────────────────────────────────────┤
│ OK Save    ▲▼ Focus   ◄► Change  BACK   │  ← key hints 13px
└─────────────────────────────────────────┘
```

**Badge colors:**
- `ONBOARD` → SUCCESS (green)
- `EXTERNAL` → CYAN_500
- `NONE` → TEXT_MUTED

Content area height: `display_height - header(18) - hints(13) = 139px`.  
Each field row: 14px. Max visible rows without scroll: ~9.

---

## Data flow

**Boot / HAL factory:**
```
flint starts → HAL factory runs
  → HwConfigStore.load() → HwConfig
  → for each category (ir, gps, lora, nfc, rf):
      if source == "onboard" and BoardProfile.*_pins is not None:
          use onboard sub-HAL (pins from BoardProfile)
      elif source == "external" and pins dict is not empty:
          use external sub-HAL (pins from hw_config.json)
      else:
          use MockHAL (no hardware configured)
```

**Settings screen:**
```
User opens "Settings" in IR category
  → IrSettings.init()
      → HwConfigStore.load() → HwSlotConfig for "ir"
      → BoardProfile.ir_pins → determines available sources
  → render() → HwSettingsBase.render()
      → source_select state or pin_form state

User changes source / pins → local state only (not yet saved)

User presses OK on Save button
  → HwConfigStore.load() → mutate "ir" slot → HwConfigStore.save()
  → return "BACK" to shell
  (changes take effect on next boot / HAL reinit)

User presses BACK
  → discard local state → return "BACK"
```

---

## File list (new / modified)

**New:**
- `flint/core/hw_config.py` — `HwSlotConfig`, `HwConfig`, `HwConfigStore`
- `flint/ui/hw_settings_base.py` — `HwSettingsBase`
- `tools/ir/ir_settings.py`
- `tools/gps/gps_settings.py`
- `tools/lora/lora_settings.py`
- `tools/nfc/nfc_settings.py`
- `tools/rf/rf_settings.py`

**Modified:**
- `flint/hal/boards/profile.py` — add `IrPins`, `GpsPins`; strip `gps_port`/`gps_baud` from `LoraPins`; add `ir_pins`, `gps_pins` to `BoardProfile`
- `flint/hal/boards/cardputer.py` — add `ir_pins=None`, `gps_pins=GpsPins(...)` (moved from `lora_pins`); remove `gps_port`/`gps_baud` from `LoraPins` instantiation
- `flint/hal/boards/rpi3b.py` — add `ir_pins=None`, `gps_pins=None`
- `flint/hal/real/lora.py` — update `RealLoraHAL` to receive `gps_pins: GpsPins | None` separately instead of reading from `LoraPins`
- `flint/hal/assembly.py` — pass `gps_pins=profile.gps_pins` when constructing `RealLoraHAL`

**Tests:**
- `tests/test_hw_config.py` — load/save, defaults, round-trip
- `tests/test_ir_settings.py` — init, source selection, pin form, save, discard

---

## Open questions (deferred)

- Exact IR GPIO numbers for Cardputer Zero onboard IR — to be filled when confirmed from schematics. For now `ir_pins=None` on all boards.
- HAL factory wiring: when `hw_config.json` is present and `source="external"`, the real IR HAL should be constructed with the user-defined pins. This is a separate implementation task.
