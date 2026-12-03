import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image
import pytest

from flint.core.hw_config import HwConfigStore
from flint.hal.boards.profile import IrPins, RfPins
from flint.ui.hw_settings_base import HwSettingsBase
from flint.core.tool import flint_tool


@pytest.fixture(autouse=True)
def _isolated_hw_config(tmp_path, monkeypatch):
    """Isolate every test in this file from the developer's real
    ~/.flint/hw_config.json — HwSettingsBase now defaults unset slots from
    the board profile (ADR-0030), so leaking the real file would make these
    tests depend on whatever machine runs them."""
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    return tmp_path


@flint_tool
class _TestSettings(HwSettingsBase):
    id = "test_hw_settings"
    name = "Settings"
    category = "Test"
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"


@flint_tool
class _TestRfSettings(HwSettingsBase):
    id = "test_rf_hw_settings"
    name = "RF Settings"
    category = "Test"
    hw_category = "rf"
    pins_class = RfPins
    board_pins_attr = "rf_pins"


def _make_ctx(ir_pins=None, rf_pins=None):
    caps = MagicMock()
    caps.has_keyboard = True
    caps.display_width = 320
    caps.display_height = 170
    profile = MagicMock()
    profile.ir_pins = ir_pins
    profile.rf_pins = rf_pins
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
    # Source row is rows[0]; its choices should not contain "Onboard"
    source_row = tool._rows[0]
    assert "Onboard" not in source_row.choices


def test_source_choices_with_onboard():
    tool = _TestSettings()
    tool.init(_make_ctx(ir_pins=IrPins(tx_gpio=12)))
    source_row = tool._rows[0]
    assert "Onboard" in source_row.choices


def test_on_key_left_right_changes_source(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx(ir_pins=None)
    tool.init(ctx)
    initial = tool.values.get("source")
    tool.on_key(ctx, "RIGHT")
    # Only meaningful if more than one choice
    source_row = tool._rows[0]
    if len(source_row.choices) > 1:
        assert tool.values.get("source") != initial


def test_on_key_back_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"


def test_save_slot_saves_and_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    result = tool.on_key(ctx, "KEY1")   # key 4 = Save (ADR-0022)
    assert result == "BACK"
    loaded = HwConfigStore.load()
    assert loaded.ir.source == tool._slot.source


def test_onboard_label_is_customizable_and_external_is_always_custom():
    """IR, NFC, RF, LoRa and GPS tools set onboard_label to the actual cap
    name (e.g. "Cap CC1101"); "Custom" is the one external/editable choice,
    shared by every category."""
    @flint_tool
    class _TestNamedOnboard(HwSettingsBase):
        id = "test_named_onboard"
        name = "Settings"
        category = "Test"
        hw_category = "rf"
        pins_class = RfPins
        board_pins_attr = "rf_pins"
        onboard_label = "Cap CC1101"

    tool = _TestNamedOnboard()
    tool.init(_make_ctx(rf_pins=RfPins(spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15)))
    source_row = tool._rows[0]
    assert source_row.choices == ["Cap CC1101", "Custom", "None"]


def test_onboard_pins_are_never_editable():
    """Pins under the named onboard-cap source must render read-only — a user
    must not be able to desync the Cap pinmap the board actually uses."""
    @flint_tool
    class _TestNamedOnboard2(HwSettingsBase):
        id = "test_named_onboard_2"
        name = "Settings"
        category = "Test"
        hw_category = "rf"
        pins_class = RfPins
        board_pins_attr = "rf_pins"
        onboard_label = "Cap CC1101"

    pins = RfPins(spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15)
    tool = _TestNamedOnboard2()
    ctx = _make_ctx(rf_pins=pins)
    tool.init(ctx)
    assert tool.values.get("source") == "Cap CC1101"  # default: board has a pinmap
    for row in tool._rows:
        if row.key != "source":
            assert row.type == "readonly", f"{row.key} must be readonly under the onboard-cap source"


def test_external_form_only_shows_editable_pin_fields():
    """RfPins carries cap-bus descriptor fields (spi_mode, overlay, ...) that
    are not user-editable GPIO numbers; the External form must not render
    them as int rows (SP3 Goal 0 typing fix)."""
    tool = _TestRfSettings()
    ctx = _make_ctx(rf_pins=None)
    tool.init(ctx)
    tool.on_key(ctx, "RIGHT")  # move source to External (no Onboard available)
    row_ids = {row.key for row in tool._rows}
    assert row_ids == {"source", "spi_bus", "spi_dev", "cs_pin", "sw0_pin", "g0_pin"}
    assert "overlay" not in row_ids
    assert "power_strategy" not in row_ids
    assert "spi_mode" not in row_ids
    assert "spi_speed_hz" not in row_ids
    assert "ext5v" not in row_ids


def test_onboard_form_still_shows_all_fields_readonly():
    """Onboard's readonly display keeps showing every field (descriptor
    values are useful to see, just not editable)."""
    from flint.hal.boards.profile import RfPins as _RfPins

    pins = _RfPins(
        spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15,
        spi_mode=0, spi_speed_hz=500_000, power_strategy="cc1101_nfc",
        overlay=None, ext5v=True,
    )
    tool = _TestRfSettings()
    ctx = _make_ctx(rf_pins=pins)
    tool.init(ctx)
    # ADR-0030: with a board pinmap and no hw_config.json yet, Onboard is
    # already the default source — no RIGHT press needed to reach it.
    assert tool.values.get("source") == "Onboard"
    row_ids = {row.key for row in tool._rows}
    assert "overlay" in row_ids
    assert "power_strategy" in row_ids
    assert "spi_mode" in row_ids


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
    tool.deinit(ctx)
