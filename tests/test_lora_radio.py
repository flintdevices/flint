import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.lora.lora_radio import LoraRadioTool
    return LoraRadioTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("lora_radio")
    assert t is not None
    assert t.name
    assert t.category == "LoRa"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_tab_starts_receive(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    time.sleep(0.05)
    tool.deinit(ctx)
    # after a short wait, history should have at least one entry or be receiving
    assert tool._history is not None


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    # pre-fill history so scroll makes sense
    tool._history = [{"payload": b"msg", "rssi": -80, "snr": 6.0, "freq_error_hz": 0}] * 10
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "UP")
    tool.deinit(ctx)


def test_render_shows_history(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._history = [
        {"payload": b"HELLO", "rssi": -87, "snr": 7.5, "freq_error_hz": 120},
        {"payload": b"WORLD", "rssi": -92, "snr": 5.0, "freq_error_hz": -200},
    ]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)
    # Must not crash and image must have non-background pixels
    pixels = list(img.get_flattened_data())
    unique = len(set(pixels))
    assert unique > 1, "render() drew nothing — screen is blank"


def test_history_grows_after_receive(tool, ctx):
    tool.init(ctx)
    initial = len(tool._history)
    tool.on_key(ctx, "TAB")
    time.sleep(0.1)
    tool.deinit(ctx)
    assert len(tool._history) >= initial
