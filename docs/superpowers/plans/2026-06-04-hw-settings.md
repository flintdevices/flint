# Hardware Settings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add per-category hardware settings screens (IR, GPS, LoRa, NFC, RF) that let users choose between onboard and external GPIO hardware, persist the choice to `~/.flint/hw_config.json`, and wire that config into the HAL factory.

**Architecture:** A shared `HwSettingsBase` class implements the full flint tool contract; five thin subclasses (one per category) declare only class-level attributes. Persistence uses a new `HwConfig`/`HwConfigStore` in `flint/core/hw_config.py` mirroring the `Prefs`/`PrefsStore` pattern. The HAL assembly reads `hw_config.json` at boot and selects the correct sub-HAL (onboard, external, or mock) for each category.

**Tech Stack:** Python 3.11+, PIL/Pillow, existing flint widget library (`SelectField`, `draw_badge`, `draw_tool_header`, `render_key_hints`, `FocusRing`), `dataclasses`, `json`.

---

## File Map

| File | Status | Responsibility |
|------|--------|----------------|
| `flint/core/hw_config.py` | **Create** | `HwSlotConfig`, `HwConfig`, `HwConfigStore` |
| `flint/hal/boards/profile.py` | **Modify** | Add `IrPins`, `GpsPins`; strip GPS from `LoraPins`; add `ir_pins`/`gps_pins` to `BoardProfile` |
| `flint/hal/boards/cardputer.py` | **Modify** | Add `ir_pins=None`, `gps_pins=GpsPins(...)`; remove GPS fields from `lora_pins` |
| `flint/hal/boards/rpi3b.py` | **Modify** | Add `ir_pins=None`, `gps_pins=None` |
| `flint/hal/real/lora.py` | **Modify** | Accept `gps_pins: GpsPins \| None` separately; stop reading GPS from `LoraPins` |
| `flint/hal/assembly.py` | **Modify** | Read `hw_config.json` at boot; pass `gps_pins` to `RealLoraHAL`; select correct sub-HAL per category |
| `flint/ui/hw_settings_base.py` | **Create** | `HwSettingsBase` — full tool contract impl, render, nav, scroll |
| `tools/ir/ir_settings.py` | **Create** | `IrSettings(HwSettingsBase)` |
| `tools/gps/gps_settings.py` | **Create** | `GpsSettings(HwSettingsBase)` |
| `tools/lora/lora_settings.py` | **Create** | `LoraSettings(HwSettingsBase)` |
| `tools/nfc/nfc_settings.py` | **Create** | `NfcSettings(HwSettingsBase)` |
| `tools/rf/rf_settings.py` | **Create** | `RfSettings(HwSettingsBase)` |
| `tests/test_hw_config.py` | **Create** | HwConfig load/save/defaults/round-trip |
| `tests/test_hw_settings.py` | **Create** | HwSettingsBase init, source selection, pin form, save, discard |
| `tests/test_board_profile.py` | **Modify** | Add assertions for new `IrPins`, `GpsPins` fields |

---

## Task 1: HwConfig persistence layer

**Files:**
- Create: `flint/core/hw_config.py`
- Create: `tests/test_hw_config.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_hw_config.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
import pytest
from pathlib import Path
from flint.core.hw_config import HwSlotConfig, HwConfig, HwConfigStore


def test_hw_slot_config_defaults():
    slot = HwSlotConfig()
    assert slot.source == "none"
    assert slot.pins == {}


def test_hw_config_defaults():
    cfg = HwConfig()
    assert cfg.ir.source == "none"
    assert cfg.gps.source == "none"
    assert cfg.lora.source == "none"
    assert cfg.nfc.source == "none"
    assert cfg.rf.source == "none"


def test_hw_config_store_load_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    cfg = HwConfigStore.load()
    assert isinstance(cfg, HwConfig)
    assert cfg.ir.source == "none"


def test_hw_config_store_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    cfg = HwConfig(
        ir=HwSlotConfig(source="onboard", pins={}),
        gps=HwSlotConfig(source="external", pins={"uart_port": "/dev/ttyS0", "uart_baud": 9600}),
        lora=HwSlotConfig(source="none", pins={}),
        nfc=HwSlotConfig(source="none", pins={}),
        rf=HwSlotConfig(source="none", pins={}),
    )
    HwConfigStore.save(cfg)
    loaded = HwConfigStore.load()
    assert loaded.ir.source == "onboard"
    assert loaded.gps.source == "external"
    assert loaded.gps.pins["uart_port"] == "/dev/ttyS0"
    assert loaded.gps.pins["uart_baud"] == 9600


def test_hw_config_store_load_partial_json(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    (tmp_path / "hw_config.json").write_text(json.dumps({"ir": {"source": "onboard", "pins": {}}}))
    cfg = HwConfigStore.load()
    assert cfg.ir.source == "onboard"
    assert cfg.gps.source == "none"   # missing → default


def test_hw_config_store_load_corrupt_json(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    (tmp_path / "hw_config.json").write_text("not json{{")
    cfg = HwConfigStore.load()  # must not raise
    assert cfg.ir.source == "none"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_config.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.core.hw_config'`

- [ ] **Step 3: Implement `flint/core/hw_config.py`**

```python
from __future__ import annotations
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path


def _config_path() -> Path:
    return Path.home() / ".flint" / "hw_config.json"


@dataclass
class HwSlotConfig:
    source: str = "none"   # "onboard" | "external" | "none"
    pins: dict = field(default_factory=dict)


@dataclass
class HwConfig:
    ir:   HwSlotConfig = field(default_factory=HwSlotConfig)
    gps:  HwSlotConfig = field(default_factory=HwSlotConfig)
    lora: HwSlotConfig = field(default_factory=HwSlotConfig)
    nfc:  HwSlotConfig = field(default_factory=HwSlotConfig)
    rf:   HwSlotConfig = field(default_factory=HwSlotConfig)


def _slot_from_dict(d: dict) -> HwSlotConfig:
    return HwSlotConfig(
        source=d.get("source", "none"),
        pins=d.get("pins", {}),
    )


class HwConfigStore:
    @staticmethod
    def load() -> HwConfig:
        try:
            data = json.loads(_config_path().read_text())
            return HwConfig(
                ir=_slot_from_dict(data.get("ir", {})),
                gps=_slot_from_dict(data.get("gps", {})),
                lora=_slot_from_dict(data.get("lora", {})),
                nfc=_slot_from_dict(data.get("nfc", {})),
                rf=_slot_from_dict(data.get("rf", {})),
            )
        except Exception:
            return HwConfig()

    @staticmethod
    def save(config: HwConfig) -> None:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(config), indent=2))
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_config.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/core/hw_config.py tests/test_hw_config.py
git commit -m "feat(core): add HwConfig persistence layer"
```

---

## Task 2: BoardProfile — add IrPins, GpsPins, strip GPS from LoraPins

**Files:**
- Modify: `flint/hal/boards/profile.py`
- Modify: `flint/hal/boards/cardputer.py`
- Modify: `flint/hal/boards/rpi3b.py`
- Modify: `tests/test_board_profile.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_board_profile.py`:

```python
from flint.hal.boards.profile import IrPins, GpsPins, LoraPins

def test_ir_pins_dataclass():
    pins = IrPins(tx_gpio=12)
    assert pins.tx_gpio == 12
    assert pins.rx_gpio is None  # optional, defaults to None

def test_ir_pins_with_rx():
    pins = IrPins(tx_gpio=12, rx_gpio=13)
    assert pins.rx_gpio == 13

def test_gps_pins_dataclass():
    pins = GpsPins(uart_port="/dev/ttyS1")
    assert pins.uart_port == "/dev/ttyS1"
    assert pins.uart_baud == 9600  # default

def test_gps_pins_custom_baud():
    pins = GpsPins(uart_port="/dev/ttyS1", uart_baud=115200)
    assert pins.uart_baud == 115200

def test_lora_pins_has_no_gps_fields():
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(LoraPins)}
    assert "gps_port" not in field_names
    assert "gps_baud" not in field_names

def test_cardputer_ir_pins_is_none():
    profile = select_board("cardputer")
    assert profile.ir_pins is None  # onboard IR GPIO not yet confirmed

def test_cardputer_gps_pins():
    profile = select_board("cardputer")
    assert isinstance(profile.gps_pins, GpsPins)
    assert profile.gps_pins.uart_port == "/dev/ttyS1"
    assert profile.gps_pins.uart_baud == 115200

def test_rpi3b_ir_pins_is_none():
    profile = select_board("rpi3b")
    assert profile.ir_pins is None

def test_rpi3b_gps_pins_is_none():
    profile = select_board("rpi3b")
    assert profile.gps_pins is None

def test_cardputer_lora_pins_has_no_gps():
    profile = select_board("cardputer")
    assert not hasattr(profile.lora_pins, "gps_port")
    assert not hasattr(profile.lora_pins, "gps_baud")
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_board_profile.py -v
```

Expected: `ImportError: cannot import name 'IrPins'` and multiple failures.

- [ ] **Step 3: Modify `flint/hal/boards/profile.py`**

Add `IrPins` and `GpsPins` dataclasses, strip `gps_port`/`gps_baud` from `LoraPins`, add `ir_pins`/`gps_pins` to `BoardProfile`.

Replace the entire file content:

```python
"""BoardProfile — frozen dataclass describing a hardware target's capabilities and pinmap."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(frozen=True)
class IrPins:
    """GPIO pinmap for IR transmitter/receiver."""
    tx_gpio: int
    rx_gpio: int | None = None


@dataclass(frozen=True)
class GpsPins:
    """UART pinmap for GPS module."""
    uart_port: str
    uart_baud: int = 9600


@dataclass(frozen=True)
class RfPins:
    """SPI pinmap for CC1101 RF module."""
    spi_bus: int
    spi_dev: int
    cs_pin:  int
    sw0_pin: int
    g0_pin:  int


@dataclass(frozen=True)
class NfcPins:
    """SPI pinmap for ST25R3916 NFC module."""
    spi_bus: int
    spi_dev: int
    cs_pin:  int
    irq_pin: int


@dataclass(frozen=True)
class LoraPins:
    """SPI pinmap for SX1262 LoRa module + PI4IOE antenna switch."""
    spi_bus:  int
    spi_dev:  int
    nss_pin:  int
    rst_pin:  int
    irq_pin:  int
    busy_pin: int
    i2c_bus:  int    # PI4IOE I/O expander controlling SX1262 antenna switch


@dataclass(frozen=True)
class BoardProfile:
    """Static description of a hardware board: capabilities and pinmaps.

    *_pins fields are None for boards where the pinmap is not yet known or
    where the hardware is not present. Attempting real_*_hal() on those
    boards raises NotImplementedError with an explicit message.
    """
    from flint.hal.capabilities import DeviceCapabilities  # local to avoid circular

    capabilities: "DeviceCapabilities"
    ir_pins:   "IrPins   | None"
    gps_pins:  "GpsPins  | None"
    rf_pins:   "RfPins   | None"
    nfc_pins:  "NfcPins  | None"
    lora_pins: "LoraPins | None"

    def real_rf_hal(self):
        if self.rf_pins is None:
            raise NotImplementedError(
                "RF pinmap TBD for this board — provide SPI bus/dev and GPIO numbers "
                "for CC1101 CS, SW0, G0 before enabling real RF hardware."
            )
        from flint.hal.real.rf import RealRfHAL
        from flint.hal.real.sys_ import RealSysHAL
        return RealRfHAL(exec_fn=RealSysHAL().exec, pins=self.rf_pins)

    def real_nfc_hal(self):
        if self.nfc_pins is None:
            raise NotImplementedError(
                "NFC pinmap TBD for this board — provide SPI bus/dev and GPIO numbers "
                "for ST25R3916 CS and IRQ before enabling real NFC hardware."
            )
        from flint.hal.real.nfc import RealNfcHAL
        return RealNfcHAL(pins=self.nfc_pins)

    def real_lora_hal(self, gps_pins: "GpsPins | None" = None):
        if self.lora_pins is None:
            raise NotImplementedError(
                "LoRa pinmap TBD for this board — provide SPI bus/dev, GPIO numbers "
                "for SX1262 NSS/RST/IRQ/BUSY before enabling real LoRa hardware."
            )
        from flint.hal.real.lora import RealLoraHAL
        return RealLoraHAL(pins=self.lora_pins, gps_pins=gps_pins)
```

- [ ] **Step 4: Update `flint/hal/boards/cardputer.py`**

```python
"""BoardProfile for M5Stack CardputerZero / Cardputer-Adv."""
from flint.hal.boards.profile import BoardProfile, IrPins, GpsPins, RfPins, NfcPins, LoraPins
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    ir_pins=None,      # onboard IR GPIO not yet confirmed from schematics
    gps_pins=GpsPins(
        uart_port="/dev/ttyS1",
        uart_baud=115200,
    ),
    rf_pins=RfPins(
        spi_bus=1,
        spi_dev=0,
        cs_pin=5,    # G5
        sw0_pin=13,  # G13 — band select
        g0_pin=15,   # G15 — GDO0
    ),
    nfc_pins=NfcPins(
        spi_bus=1,
        spi_dev=1,
        cs_pin=6,    # G6
        irq_pin=4,   # G4
    ),
    lora_pins=LoraPins(
        spi_bus=1,
        spi_dev=0,
        nss_pin=5,    # G5
        rst_pin=3,    # G3
        irq_pin=4,    # G4 — DIO1
        busy_pin=6,   # G6
        i2c_bus=1,    # G8/G9 — PI4IOE antenna switch
    ),
)
```

- [ ] **Step 5: Update `flint/hal/boards/rpi3b.py`**

```python
"""BoardProfile for Raspberry Pi 3B.

Pinmap is a PLACEHOLDER — GPIO/SPI assignments for all modules have not
been measured or confirmed. Do NOT invent values.
"""
from flint.hal.boards.profile import BoardProfile
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

RPI3B_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    ir_pins=None,    # PENDING: no onboard IR on RPi3B
    gps_pins=None,   # PENDING: RPi3B GPS UART pinmap TBD
    rf_pins=None,    # PENDING: RPi3B CC1101 pinmap TBD
    nfc_pins=None,   # PENDING: RPi3B ST25R3916 pinmap TBD
    lora_pins=None,  # PENDING: RPi3B SX1262 pinmap TBD
)
```

- [ ] **Step 6: Update `flint/hal/boards/__init__.py` emulator/flipper profiles**

Open `flint/hal/boards/__init__.py` and add `ir_pins=None, gps_pins=None` to the emulator and flipper `BoardProfile` instantiations. Also update the import line to include `IrPins, GpsPins`:

```python
# In the emulator_profile and flipper_profile BoardProfile() calls, add:
ir_pins=None,
gps_pins=CARDPUTER_PROFILE.gps_pins,  # emulator inherits Cardputer GPS
# flipper:
ir_pins=None,
gps_pins=None,
```

- [ ] **Step 7: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_board_profile.py -v
```

Expected: all tests PASS including new ones.

- [ ] **Step 8: Run full test suite to catch regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing (some may fail due to `LoraPins` change — fix in next step).

- [ ] **Step 9: Commit**

```bash
git add flint/hal/boards/ tests/test_board_profile.py
git commit -m "feat(hal): add IrPins, GpsPins; move GPS out of LoraPins"
```

---

## Task 3: Update RealLoraHAL to accept gps_pins separately

**Files:**
- Modify: `flint/hal/real/lora.py`
- Modify: `flint/hal/assembly.py`

- [ ] **Step 1: Update `flint/hal/real/lora.py`**

Change `RealLoraHAL.__init__` to accept `gps_pins` as a separate parameter and update the GPS UART usage:

```python
# Change __init__ signature from:
def __init__(self, pins) -> None:

# To:
def __init__(self, pins, gps_pins=None) -> None:
    self._pins     = pins
    self._gps_pins = gps_pins   # GpsPins | None
    self._spi: Any    = None
    self._gpio_ready  = False
    self._i2c: Any    = None
    self._configured  = False
    self._freq_mhz: float = 915.0
```

Then find the GPS UART usage (line ~244) and update it:

```python
# Change from:
ser = serial.Serial(self._pins.gps_port, self._pins.gps_baud, timeout=1.0)

# To:
if self._gps_pins is None:
    return
ser = serial.Serial(self._gps_pins.uart_port, self._gps_pins.uart_baud, timeout=1.0)
```

- [ ] **Step 2: Update `flint/hal/assembly.py`**

In `build_real_subhals`, pass `gps_pins` to `RealLoraHAL`:

```python
# Change from:
lora_hal = RealLoraHAL(pins=profile.lora_pins)

# To:
lora_hal = RealLoraHAL(pins=profile.lora_pins, gps_pins=profile.gps_pins)
```

- [ ] **Step 3: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing.

- [ ] **Step 4: Commit**

```bash
git add flint/hal/real/lora.py flint/hal/assembly.py
git commit -m "fix(hal): pass gps_pins separately to RealLoraHAL"
```

---

## Task 4: Wire hw_config.json into HAL assembly

**Files:**
- Modify: `flint/hal/assembly.py`

The factory reads `hw_config.json` at boot and selects the correct sub-HAL per category. Since real IR/GPS HAL implementations don't exist yet, the wiring produces the correct selection logic but falls back to mock when the real HAL is pending.

- [ ] **Step 1: Update `build_real_subhals` in `flint/hal/assembly.py`**

```python
def build_real_subhals(profile) -> dict:
    from flint.hal.real.wifi    import RealWifiHAL
    from flint.hal.real.hid     import RealHidHAL
    from flint.hal.real.sys_    import RealSysHAL
    from flint.hal.real.rf      import RealRfHAL
    from flint.hal.real.nfc     import RealNfcHAL
    from flint.hal.real.lora    import RealLoraHAL
    from flint.hal.mock.bt      import MockBtHAL
    from flint.hal.mock.ir      import MockIrHAL
    from flint.hal.mock.storage import MockStorageHAL
    from flint.hal.mock.nrf24   import MockNrf24HAL

    from flint.core.hw_config import HwConfigStore
    from flint.hal.boards.profile import IrPins

    hw_cfg = HwConfigStore.load()

    sys_hal  = RealSysHAL()

    # IR: select sub-HAL based on hw_config
    ir_slot = hw_cfg.ir
    if ir_slot.source == "onboard" and profile.ir_pins is not None:
        ir_hal = MockIrHAL()   # PENDING: real IR HAL — swap when implemented
    elif ir_slot.source == "external" and ir_slot.pins:
        ir_hal = MockIrHAL()   # PENDING: real IR HAL with external pins
    else:
        ir_hal = MockIrHAL()   # not configured

    # GPS pins: prefer hw_config external override, else use board onboard
    gps_slot = hw_cfg.gps
    if gps_slot.source == "external" and gps_slot.pins:
        from flint.hal.boards.profile import GpsPins as _GpsPins
        resolved_gps_pins = _GpsPins(**gps_slot.pins)
    elif gps_slot.source == "onboard" and profile.gps_pins is not None:
        resolved_gps_pins = profile.gps_pins
    else:
        resolved_gps_pins = profile.gps_pins  # None or board default

    rf_hal   = RealRfHAL(exec_fn=sys_hal.exec, pins=profile.rf_pins)
    nfc_hal  = RealNfcHAL(pins=profile.nfc_pins)
    lora_hal = RealLoraHAL(pins=profile.lora_pins, gps_pins=resolved_gps_pins)

    return dict(
        wifi    = RealWifiHAL(exec_fn=sys_hal.exec),
        bt      = MockBtHAL(),
        ir      = ir_hal,
        storage = MockStorageHAL(),
        sys     = sys_hal,
        hid     = RealHidHAL(),
        rf      = rf_hal,
        nfc     = nfc_hal,
        lora    = lora_hal,
        nrf24   = MockNrf24HAL(),
    )
```

- [ ] **Step 2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing.

- [ ] **Step 3: Commit**

```bash
git add flint/hal/assembly.py
git commit -m "feat(hal): wire hw_config.json into HAL assembly"
```

---

## Task 5: HwSettingsBase — shared UI base class

**Files:**
- Create: `flint/ui/hw_settings_base.py`
- Create: `tests/test_hw_settings.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_hw_settings.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock, patch
from PIL import Image

from flint.core.hw_config import HwConfig, HwSlotConfig, HwConfigStore
from flint.hal.boards.profile import IrPins
from flint.ui.hw_settings_base import HwSettingsBase
from flint.core.tool import flint_tool


@flint_tool
class _TestSettings(HwSettingsBase):
    id = "test_hw_settings"
    name = "Settings"
    category = "Test"
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"


def _make_ctx(ir_pins=None):
    caps = MagicMock()
    caps.has_keyboard = True
    caps.display_width = 320
    caps.display_height = 170
    profile = MagicMock()
    profile.ir_pins = ir_pins
    ctx = MagicMock()
    ctx.capabilities = caps
    ctx.hal.capabilities.return_value = caps
    ctx.profile = profile
    return ctx


def test_init_loads_hw_config(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    tool.init(_make_ctx())
    assert tool._slot.source == "none"


def test_source_choices_no_onboard():
    tool = _TestSettings()
    tool.init(_make_ctx(ir_pins=None))
    assert "Onboard" not in tool._source_field.choices


def test_source_choices_with_onboard():
    tool = _TestSettings()
    tool.init(_make_ctx(ir_pins=IrPins(tx_gpio=12)))
    assert "Onboard" in tool._source_field.choices


def test_on_key_left_right_changes_source(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx(ir_pins=None)
    tool.init(ctx)
    initial = tool._source_field.value
    tool.on_key(ctx, "RIGHT")
    assert tool._source_field.value != initial or len(tool._source_field.choices) == 1


def test_on_key_back_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"


def test_on_key_ok_saves_and_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    # Navigate to Save button (focus index past all pin fields)
    tool._focus_idx = tool._save_focus_idx()
    result = tool.on_key(ctx, "OK")
    assert result == "BACK"
    loaded = HwConfigStore.load()
    assert loaded.ir.source == tool._slot.source


def test_render_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx(ir_pins=IrPins(tx_gpio=12))
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_deinit_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_settings.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ui.hw_settings_base'`

- [ ] **Step 3: Implement `flint/ui/hw_settings_base.py`**

```python
from __future__ import annotations

import dataclasses
from typing import Any

from PIL import Image

from flint.core.hw_config import HwConfig, HwConfigStore, HwSlotConfig
from flint.display.config import ScaledDraw
from flint.display.theme import CYAN_500, SUCCESS, TEXT_MUTED, TEXT_PRIMARY, VOID, load_font
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.widgets.select_field import SelectField

_PAD_X = 6
_PAD_Y = 4
_ROW_H = 14
_HINT_H = 13
_SCROLL_W = 6

_SOURCE_ONBOARD  = "Onboard"
_SOURCE_EXTERNAL = "External"
_SOURCE_NONE     = "None"

_BADGE_VARIANT = {
    "onboard":  "success",
    "external": "cyan",
    "none":     "muted",
}

_SOURCE_KEY = {
    _SOURCE_ONBOARD:  "onboard",
    _SOURCE_EXTERNAL: "external",
    _SOURCE_NONE:     "none",
}


def _pins_fields(pins_class) -> list[dataclasses.Field]:
    return dataclasses.fields(pins_class)


class HwSettingsBase:
    """Base class for per-category hardware settings tools.

    Subclasses declare class-level attributes only:
        hw_category:     str         — key in HwConfig ("ir", "gps", etc.)
        pins_class:      type        — frozen dataclass whose fields drive the pin form
        board_pins_attr: str         — attribute name on BoardProfile (e.g. "ir_pins")
    """

    hw_category: str
    pins_class: type
    board_pins_attr: str

    def __init__(self) -> None:
        self._slot: HwSlotConfig = HwSlotConfig()
        self._source_field: SelectField = SelectField("Source", [])
        self._pin_values: dict[str, str] = {}
        self._focus_idx: int = 0
        self._scroll_offset: int = 0
        self._profile: Any = None
        self._has_keyboard: bool = True

    def init(self, ctx: Any) -> None:
        cfg = HwConfigStore.load()
        self._slot = getattr(cfg, self.hw_category)
        self._profile = getattr(ctx, "profile", None)
        self._has_keyboard = getattr(getattr(ctx, "capabilities", None), "has_keyboard", True)

        has_onboard = self._onboard_pins() is not None
        choices = ([_SOURCE_ONBOARD] if has_onboard else []) + [_SOURCE_EXTERNAL, _SOURCE_NONE]

        label_map = {v: k for k, v in _SOURCE_KEY.items()}
        current_label = label_map.get(self._slot.source, _SOURCE_NONE)
        if current_label not in choices:
            current_label = choices[0]

        self._source_field = SelectField("Source", choices, current_label)
        self._pin_values = {f.name: str(self._slot.pins.get(f.name, "")) for f in _pins_fields(self.pins_class)}
        self._focus_idx = 0
        self._scroll_offset = 0

    def deinit(self, ctx: Any) -> None:
        pass

    def _onboard_pins(self) -> Any:
        if self._profile is None:
            return None
        return getattr(self._profile, self.board_pins_attr, None)

    def _is_external(self) -> bool:
        return self._source_field.value == _SOURCE_EXTERNAL

    def _is_onboard(self) -> bool:
        return self._source_field.value == _SOURCE_ONBOARD

    def _pin_fields(self) -> list[dataclasses.Field]:
        return _pins_fields(self.pins_class)

    def _total_focus_items(self) -> int:
        if self._is_external():
            return 1 + len(self._pin_fields()) + 1  # source + pins + Save
        return 1 + 1  # source + Save

    def _save_focus_idx(self) -> int:
        return self._total_focus_items() - 1

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        n = self._total_focus_items()

        if key == "UP":
            self._focus_idx = max(0, self._focus_idx - 1)
            self._clamp_scroll(ctx)
            return None

        if key == "DOWN":
            self._focus_idx = min(n - 1, self._focus_idx + 1)
            self._clamp_scroll(ctx)
            return None

        if self._focus_idx == 0:
            # Source SelectField
            if key in ("LEFT", "RIGHT"):
                self._source_field.on_key(key)
                self._focus_idx = 0
                self._scroll_offset = 0
            return None

        if self._focus_idx == self._save_focus_idx():
            if key == "OK":
                self._save(ctx)
                return "BACK"
            return None

        # Pin field
        pin_idx = self._focus_idx - 1
        fields = self._pin_fields()
        if pin_idx >= len(fields):
            return None
        field = fields[pin_idx]
        current = self._pin_values.get(field.name, "")
        if key == "RIGHT":
            try:
                self._pin_values[field.name] = str(int(current) + 1)
            except ValueError:
                self._pin_values[field.name] = "0"
        elif key == "LEFT":
            try:
                self._pin_values[field.name] = str(int(current) - 1)
            except ValueError:
                self._pin_values[field.name] = "0"
        return None

    def _clamp_scroll(self, ctx: Any) -> None:
        h = getattr(getattr(ctx, "capabilities", None), "display_height", 170)
        content_h = h - HEADER_H - _HINT_H
        visible = content_h // _ROW_H
        if self._focus_idx < self._scroll_offset:
            self._scroll_offset = self._focus_idx
        elif self._focus_idx >= self._scroll_offset + visible:
            self._scroll_offset = self._focus_idx - visible + 1

    def _save(self, ctx: Any) -> None:
        source_key = _SOURCE_KEY.get(self._source_field.value, "none")
        pins: dict = {}
        if self._is_external():
            for f in self._pin_fields():
                raw = self._pin_values.get(f.name, "")
                if raw:
                    try:
                        pins[f.name] = int(raw)
                    except ValueError:
                        pins[f.name] = raw

        cfg = HwConfigStore.load()
        setattr(cfg, self.hw_category, HwSlotConfig(source=source_key, pins=pins))
        HwConfigStore.save(cfg)

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg if hasattr(t, "bg") else VOID)
        draw_tool_header(draw, img, f"{self.category.upper()}  SETTINGS")

        # Badge
        source_key = _SOURCE_KEY.get(self._source_field.value, "none")
        badge_variant = _BADGE_VARIANT.get(source_key, "muted")
        badge_label = source_key.upper()
        badge_w = len(badge_label) * 6 + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), badge_label, variant=badge_variant)

        font_sm = load_font("sm")
        font_xs = load_font("xs")
        content_h = h - HEADER_H - _HINT_H
        visible_rows = content_h // _ROW_H

        # Build the list of rows to render
        rows: list[tuple[str, str, bool, bool]] = []  # (label, value, focused, editable)
        rows.append(("Source", self._source_field.value, self._focus_idx == 0, True))

        if self._is_external():
            for i, f in enumerate(self._pin_fields()):
                focused = self._focus_idx == (i + 1)
                rows.append((f.name, self._pin_values.get(f.name, ""), focused, True))
        elif self._is_onboard():
            onboard = self._onboard_pins()
            if onboard is not None:
                for f in _pins_fields(type(onboard)):
                    val = getattr(onboard, f.name, None)
                    rows.append((f.name, str(val) if val is not None else "—", False, False))

        save_focused = self._focus_idx == self._save_focus_idx()
        rows.append(("[  SAVE  ]", "", save_focused, True))

        visible = rows[self._scroll_offset: self._scroll_offset + visible_rows]

        y = HEADER_H + _PAD_Y
        for label, value, focused, editable in visible:
            if focused:
                draw.rectangle([0, y - 1, w - _SCROLL_W - 1, y + _ROW_H - 2], fill=t.muted if hasattr(t, "muted") else TEXT_MUTED)

            if label.startswith("["):
                # Save button
                lx = w // 2 - len(label) * 3
                draw.text((lx, y), label, font=font_sm, fill=SUCCESS if focused else TEXT_PRIMARY)
            else:
                draw.text((_PAD_X, y), label, font=font_xs, fill=TEXT_PRIMARY if focused else TEXT_MUTED)
                if editable and value:
                    val_str = f"◄ {value} ►" if focused and editable and label != "Source" else value
                    vx = w - _PAD_X - _SCROLL_W - draw.textlength(val_str, font=font_xs)
                    draw.text((vx, y), val_str, font=font_xs, fill=CYAN_500 if focused else TEXT_PRIMARY)
                elif value:
                    vx = w - _PAD_X - _SCROLL_W - draw.textlength(value, font=font_xs)
                    draw.text((vx, y), value, font=font_xs, fill=TEXT_MUTED)
            y += _ROW_H

        # Scroll indicators
        if self._scroll_offset > 0:
            draw.text((w - _SCROLL_W, HEADER_H + _PAD_Y), "▲", font=font_xs, fill=TEXT_MUTED)
        if self._scroll_offset + visible_rows < len(rows):
            draw.text((w - _SCROLL_W, h - _HINT_H - _ROW_H), "▼", font=font_xs, fill=TEXT_MUTED)

        render_key_hints(
            draw, img,
            hints=[("OK", "Save"), ("▲▼", "Focus"), ("◄►", "Change"), ("BACK", "Cancel")],
            has_keyboard=self._has_keyboard,
        )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hw_settings.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/hw_settings_base.py tests/test_hw_settings.py
git commit -m "feat(ui): add HwSettingsBase shared settings screen"
```

---

## Task 6: Five settings tool subclasses

**Files:**
- Create: `tools/ir/ir_settings.py`
- Create: `tools/gps/gps_settings.py`
- Create: `tools/lora/lora_settings.py`
- Create: `tools/nfc/nfc_settings.py`
- Create: `tools/rf/rf_settings.py`

- [ ] **Step 1: Create `tools/ir/ir_settings.py`**

```python
from flint.core.tool import flint_tool
from flint.hal.boards.profile import IrPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class IrSettings(HwSettingsBase):
    id = "ir_settings"
    name = "Settings"
    category = "IR"
    icon = None
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"
```

- [ ] **Step 2: Create `tools/gps/gps_settings.py`**

```python
from flint.core.tool import flint_tool
from flint.hal.boards.profile import GpsPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class GpsSettings(HwSettingsBase):
    id = "gps_settings"
    name = "Settings"
    category = "GPS"
    icon = None
    hw_category = "gps"
    pins_class = GpsPins
    board_pins_attr = "gps_pins"
```

- [ ] **Step 3: Create `tools/lora/lora_settings.py`**

```python
from flint.core.tool import flint_tool
from flint.hal.boards.profile import LoraPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class LoraSettings(HwSettingsBase):
    id = "lora_settings"
    name = "Settings"
    category = "LoRa"
    icon = None
    hw_category = "lora"
    pins_class = LoraPins
    board_pins_attr = "lora_pins"
```

- [ ] **Step 4: Create `tools/nfc/nfc_settings.py`**

```python
from flint.core.tool import flint_tool
from flint.hal.boards.profile import NfcPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class NfcSettings(HwSettingsBase):
    id = "nfc_settings"
    name = "Settings"
    category = "NFC"
    icon = None
    hw_category = "nfc"
    pins_class = NfcPins
    board_pins_attr = "nfc_pins"
```

- [ ] **Step 5: Create `tools/rf/rf_settings.py`**

```python
from flint.core.tool import flint_tool
from flint.hal.boards.profile import RfPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class RfSettings(HwSettingsBase):
    id = "rf_settings"
    name = "Settings"
    category = "RF"
    icon = None
    hw_category = "rf"
    pins_class = RfPins
    board_pins_attr = "rf_pins"
```

- [ ] **Step 6: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing. Registry validates the tool contract automatically.

- [ ] **Step 7: Commit**

```bash
git add tools/ir/ir_settings.py tools/gps/gps_settings.py tools/lora/lora_settings.py tools/nfc/nfc_settings.py tools/rf/rf_settings.py
git commit -m "feat(tools): add Settings tool for IR, GPS, LoRa, NFC, RF categories"
```

---

## Task 7: Final verification

- [ ] **Step 1: Run lint**

```bash
make lint
```

Expected: no errors from ruff or mypy.

- [ ] **Step 2: Run full test suite**

```bash
make test
```

Expected: all passing.

- [ ] **Step 3: Smoke test in emulator**

```bash
make run
```

Navigate to each category menu (IR, GPS, LoRa, NFC, RF) and confirm "Settings" appears. Open it, change source with LEFT/RIGHT, verify badge updates. Select External, verify pin fields appear with scroll if needed. Press OK and confirm it returns to menu without crashing. Press BACK from a dirty state and confirm it discards changes.

- [ ] **Step 4: Final commit if any fixes were needed**

```bash
git add -p
git commit -m "fix(hw-settings): address issues found during smoke test"
```
