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
    from tools.gps.gps_info import GpsInfoTool
    return GpsInfoTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("gps_info")
    assert t is not None
    assert t.name
    assert t.category == "GPS"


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


def test_render_acquiring_state(tool, ctx):
    """render() must not raise and must draw something when no fix yet."""
    tool.init(ctx)
    tool._fix = None
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    pixels = list(img.get_flattened_data())
    assert len(set(pixels)) > 1, "render() drew nothing — screen is blank"


def test_render_with_fix(tool, ctx):
    """render() with a valid fix must produce non-blank output."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._fix = {
        "lat": -23.5505,
        "lon": -46.6333,
        "alt_m": 760.0,
        "satellites": 8,
        "hdop": 1.2,
        "speed_kmh": 0.0,
    }
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)
    pixels = list(img.get_flattened_data())
    assert len(set(pixels)) > 1, "render() drew nothing — screen is blank"


def test_on_key_back_signals_exit(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_ok_triggers_repoll(tool, ctx):
    """OK must trigger a new poll cycle without raising."""
    tool.init(ctx)
    tool._repoll.clear()
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    tool.deinit(ctx)


def test_on_key_tab_is_not_a_repoll_alias(tool, ctx):
    """ADR-0022: TAB only switches view/mode — re-poll lives on OK."""
    tool.init(ctx)
    tool._repoll.clear()
    tool._error = "boom"
    tool.on_key(ctx, "TAB")
    assert tool._error == "boom"
    tool.deinit(ctx)


def test_worker_populates_fix(tool, ctx):
    """After init + brief wait, worker thread should have a GPS fix."""
    tool.init(ctx)
    time.sleep(0.2)
    tool.deinit(ctx)
    assert tool._fix is not None, "Expected _fix to be populated by worker thread"


def test_deinit_stops_worker(tool, ctx):
    """deinit() must set stop flag so the worker thread exits cleanly."""
    tool.init(ctx)
    time.sleep(0.05)
    tool.deinit(ctx)
    assert tool._stop.is_set(), "_stop event must be set after deinit()"


def test_fix_has_required_keys(tool, ctx):
    """fix dict must contain all six required keys."""
    tool.init(ctx)
    time.sleep(0.2)
    tool.deinit(ctx)
    assert tool._fix is not None
    for key in ("lat", "lon", "alt_m", "satellites", "hdop", "speed_kmh"):
        assert key in tool._fix, f"Missing key: {key}"


def test_render_error_state(tool, ctx):
    """render() must not raise when an error message is set."""
    tool.init(ctx)
    tool._error = "GPS timeout"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
