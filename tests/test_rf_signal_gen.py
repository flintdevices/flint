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
    from tools.rf.rf_signal_gen import RfSignalGenTool
    return RfSignalGenTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_signal_gen")
    assert tool is not None
    assert tool.name
    assert tool.category == "RF"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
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


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_tab_switches_focus_between_key_and_freq(tool, ctx):
    tool.init(ctx)
    assert tool._focus == "key"
    tool.on_key(ctx, "TAB")
    assert tool._focus == "freq"
    tool.on_key(ctx, "TAB")
    assert tool._focus == "key"
    tool.deinit(ctx)


def test_up_down_adjust_focused_field_like_left_right(tool, ctx):
    """UP/DOWN must adjust the focused value, not switch focus (that is TAB's job)."""
    tool.init(ctx)
    tool._focus = "key"
    start = tool._key
    tool.on_key(ctx, "UP")
    assert tool._key == start + 1
    assert tool._focus == "key"
    tool.on_key(ctx, "DOWN")
    assert tool._key == start
    assert tool._focus == "key"
    tool.deinit(ctx)


def test_tab_switches_focus_between_key_and_freq(tool, ctx):
    tool.init(ctx)
    assert tool._focus == "key"
    tool.on_key(ctx, "TAB")
    assert tool._focus == "freq"
    tool.on_key(ctx, "TAB")
    assert tool._focus == "key"
    tool.deinit(ctx)


def test_right_increments_focused_key_field(tool, ctx):
    tool.init(ctx)
    tool._focus = "key"
    start = tool._key
    tool.on_key(ctx, "RIGHT")
    assert tool._key == start + 1
    tool.deinit(ctx)


def test_left_decrements_focused_key_field_without_going_negative(tool, ctx):
    tool.init(ctx)
    tool._focus = "key"
    tool._key = 0
    tool.on_key(ctx, "LEFT")
    assert tool._key == 0
    tool.deinit(ctx)


def test_right_tunes_freq_when_freq_focused(tool, ctx):
    tool.init(ctx)
    tool._focus = "freq"
    start = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz > start
    tool.deinit(ctx)


def test_ok_sends_the_encoded_key_via_transmit():
    calls = []

    class _StubHAL:
        def rf_transmit(self, signal, freq_mhz):
            calls.append((dict(signal), freq_mhz))

    class _StubCtx:
        hal = _StubHAL()

    from tools.rf.rf_signal_gen import RfSignalGenTool
    tool = RfSignalGenTool()
    tool.init(_StubCtx())
    tool._key = 0x005628A2
    tool._freq_mhz = 434.075
    tool.on_key(_StubCtx(), "OK")
    time.sleep(0.05)

    assert len(calls) == 1
    signal, freq = calls[0]
    assert freq == 434.075
    assert signal["protocol"] == "Princeton (EV1527)"
    assert signal["key"] == 0x005628A2

    from tools.rf.protocols import decode_princeton
    decoded = decode_princeton(signal["data"])
    assert decoded is not None
    assert decoded["key"] == 0x005628A2
