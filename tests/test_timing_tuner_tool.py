"""Timing Tuner tool contract tests (issue #279, ProtoPirate port)."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.rf.timing_tuner import TimingTunerTool
    return TimingTunerTool()


def _render(t):
    img = Image.new("RGB", (320, 170))
    t.render(ScaledDraw(img), img)
    return img


def _wait(pred, timeout=2.0):
    end = time.time() + timeout
    while not pred() and time.time() < end:
        time.sleep(0.01)
    return pred()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("timing_tuner")
    assert t is not None and t.category == "RF" and t.name == "Timing Tuner"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    _render(tool)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_tune_adjusts_frequency_with_left_right(tool, ctx):
    tool.init(ctx)
    start = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz > start
    tool.on_key(ctx, "LEFT")
    tool.on_key(ctx, "LEFT")
    assert tool._freq_mhz < start
    tool.deinit(ctx)


def test_ok_starts_listening_and_produces_a_result(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._listening is True
    _render(tool)
    assert _wait(lambda: not tool._listening)
    assert tool._result is not None or tool._error is not None
    tool.deinit(ctx)


def test_back_while_listening_stops_without_leaving_the_tool(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool.on_key(ctx, "BACK") is None
    assert tool._listening is False
    tool.deinit(ctx)


def test_back_from_results_returns_to_tune_screen(tool, ctx):
    tool.init(ctx)
    tool._result = {"matched_protocol": "Fiat V0", "lines": ["x"]}
    assert tool.on_key(ctx, "BACK") is None
    assert tool._result is None
    tool.deinit(ctx)


def test_back_from_tune_screen_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_scroll_up_down_only_while_showing_results(tool, ctx):
    tool.init(ctx)
    tool._result = {"matched_protocol": "Fiat V0", "lines": ["a", "b", "c"]}
    tool.on_key(ctx, "DOWN")
    assert tool._scroll == 1
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)


def test_render_listening_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._listening = True
    tool._listen_started = time.monotonic()
    _render(tool)
    tool.deinit(ctx)


def test_render_error_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._error = "Receive timeout"
    _render(tool)
    tool.deinit(ctx)


def test_render_results_state_does_not_raise(tool, ctx):
    from tools.rf.timing_tuner import result_lines
    from tools.rf.timing_tuner_data import ProtocolTiming, analyze_timing
    tool.init(ctx)
    timing = ProtocolTiming("Fiat V0", 200, 400, 100, 64)
    stats = analyze_timing([200, -400] * 10, timing)
    tool._result = {"matched_protocol": "Fiat V0", "lines": result_lines("Fiat V0", timing, stats)}
    _render(tool)
    tool.deinit(ctx)


def test_render_results_with_no_matched_protocol_does_not_raise(tool, ctx):
    from tools.rf.timing_tuner import result_lines
    from tools.rf.timing_tuner_data import analyze_timing
    tool.init(ctx)
    stats = analyze_timing([200, -400] * 10, None)
    tool._result = {"matched_protocol": None, "lines": result_lines(None, None, stats)}
    _render(tool)
    tool.deinit(ctx)
