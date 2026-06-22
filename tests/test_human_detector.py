import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest

from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.wifi.human_detector import _THRESHOLD_STEP


def _variance(values: list[float]) -> float:
    """Population variance — same formula the tool uses."""
    from tools.wifi.human_detector import _population_variance
    return _population_variance(values)


def test_variance_engine_known_values():
    # [10, 20] → mean=15, squared diffs=[25,25], var=25
    assert _variance([10.0, 20.0]) == pytest.approx(25.0)


def test_variance_engine_constant_returns_zero():
    assert _variance([-60.0, -60.0, -60.0]) == pytest.approx(0.0)


def test_variance_engine_single_value():
    assert _variance([-50.0]) == pytest.approx(0.0)


def test_variance_engine_empty():
    assert _variance([]) == pytest.approx(0.0)


def test_normalisation_autoscale():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    eng.push_rssi(-60.0)
    eng.push_rssi(-50.0)  # variance = 25
    eng.tick()
    first = eng.motion_now
    # push bigger swing — autoscale must grow
    for _ in range(30):
        eng.push_rssi(-40.0)
        eng.push_rssi(-80.0)
    eng.tick()
    assert eng.motion_now <= 1.0
    assert eng.motion_now >= first or eng.var_max > 25.0


def test_normalised_value_never_exceeds_one():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    for v in [-100.0, 0.0, -100.0, 0.0, -100.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.motion_now <= 1.0


def test_presence_above_threshold():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.01)
    for v in [-60.0, -40.0, -60.0, -40.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.presence is True


def test_presence_below_threshold():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.99)
    for v in [-60.0, -59.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.presence is False


def test_calibration_resets_state():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    for v in [-60.0, -40.0]:
        eng.push_rssi(v)
    eng.tick()
    eng.calibrate()
    assert len(eng._rssi_window) == 0
    assert len(eng._motion_history) == 0
    assert eng.var_max == pytest.approx(1.0)


def test_threshold_clamp_upper():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.93)
    eng.adjust_threshold(+0.05)
    assert eng.threshold == pytest.approx(0.95)
    eng.adjust_threshold(+0.05)  # must not exceed 0.95
    assert eng.threshold == pytest.approx(0.95)


def test_threshold_clamp_lower():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.07)
    eng.adjust_threshold(-0.05)
    assert eng.threshold == pytest.approx(0.05)
    eng.adjust_threshold(-0.05)  # must not go below 0.05
    assert eng.threshold == pytest.approx(0.05)


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.human_detector import HumanDetector
    return HumanDetector()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("human_detector")
    assert t is not None
    assert t.name
    assert t.category == "WiFi"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_on_key_f2_raises_threshold(tool, ctx):
    tool.init(ctx)
    before = tool._engine.threshold
    tool.on_key(ctx, "F2")
    assert tool._engine.threshold == pytest.approx(before + _THRESHOLD_STEP)
    tool.deinit(ctx)


def test_on_key_f3_lowers_threshold(tool, ctx):
    tool.init(ctx)
    before = tool._engine.threshold
    tool.on_key(ctx, "F3")
    assert tool._engine.threshold == pytest.approx(before - _THRESHOLD_STEP)
    tool.deinit(ctx)


def test_on_key_ok_calibrates(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.on_key(ctx, "OK")
    assert tool._calibrating is True
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_shows_content(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    pixels = [img.getpixel((x, 30)) for x in range(4, 316, 10)]
    assert any(sum(p) > 30 for p in pixels), "Expected visible content"


def test_render_calibrating_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # trigger calibration
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise during calibration
    tool.deinit(ctx)
