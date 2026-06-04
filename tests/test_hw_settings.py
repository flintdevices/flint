import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock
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
