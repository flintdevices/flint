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
    from tools.rf.rf_bruteforce import RfBruteforceTool
    return RfBruteforceTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_bruteforce")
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


def test_left_right_adjust_bit_count_when_idle(tool, ctx):
    tool.init(ctx)
    start = tool._bits
    tool.on_key(ctx, "RIGHT")
    assert tool._bits == start + 1
    tool.on_key(ctx, "LEFT")
    tool.on_key(ctx, "LEFT")
    assert tool._bits == start - 1
    tool.deinit(ctx)


def test_bit_count_adjustment_ignored_while_running(tool, ctx):
    tool.init(ctx)
    tool._running = True
    bits = tool._bits
    tool.on_key(ctx, "RIGHT")
    assert tool._bits == bits
    tool.deinit(ctx)


def test_worker_transmits_every_code_in_order_for_small_bit_count():
    calls = []

    class _StubHAL:
        def rf_transmit(self, signal, freq_mhz):
            calls.append(signal["key"])

    class _StubCtx:
        hal = _StubHAL()

    from tools.rf.rf_bruteforce import RfBruteforceTool
    tool = RfBruteforceTool()
    tool._ctx = _StubCtx()
    tool._bits = 3  # 8 codes — fast and exhaustive to verify order
    tool._stop.clear()
    tool._running = True

    tool._worker()

    assert calls == list(range(8))
    assert tool._running is False


def test_back_stops_a_running_sweep_early():
    class _StubHAL:
        def __init__(self, tool):
            self._tool = tool
            self.calls = 0

        def rf_transmit(self, signal, freq_mhz):
            self.calls += 1
            if self.calls == 2:
                self._tool._stop.set()

    class _StubCtx:
        def __init__(self, hal):
            self.hal = hal

    from tools.rf.rf_bruteforce import RfBruteforceTool
    tool = RfBruteforceTool()
    hal = _StubHAL(tool)
    tool._ctx = _StubCtx(hal)
    tool._bits = 4  # 16 codes — would all run if BACK didn't cut it short
    tool._stop.clear()
    tool._running = True

    tool._worker()

    assert hal.calls == 2
    assert tool._running is False


def test_back_while_running_stops_but_stays_then_exits_when_idle(tool, ctx):
    tool.init(ctx)
    tool._running = True
    assert tool.on_key(ctx, "BACK") is None
    assert tool._running is False
    tool._error = "boom"
    assert tool.on_key(ctx, "BACK") is None and tool._error is None
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)
