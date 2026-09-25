import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image

from flint.core.hw_config import HwConfigStore
from flint.hal.boards.profile import IrPins, RfPins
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


def test_on_key_ok_saves_and_returns_back(tmp_path, monkeypatch):
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    tool = _TestSettings()
    ctx = _make_ctx()
    tool.init(ctx)
    # Navigate to Save button
    tool._index = tool._total_items() - 1
    result = tool.on_key(ctx, "OK")
    assert result == "BACK"
    loaded = HwConfigStore.load()
    assert loaded.ir.source == tool._slot.source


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
    tool.on_key(ctx, "RIGHT")  # move source to Onboard (first choice, wraps from default None)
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
