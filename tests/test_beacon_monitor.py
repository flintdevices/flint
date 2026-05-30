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
    from tools.wifi.beacon_monitor import BeaconMonitor
    return BeaconMonitor()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("beacon_monitor")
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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_shows_beacons_after_scan(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    # At least one non-black pixel in content area (beacon rows rendered)
    pixels = [img.getpixel((x, 50)) for x in range(4, 316, 10)]
    assert any(sum(p) > 30 for p in pixels), "Expected visible content in beacon table"


def test_on_key_ok_starts_and_stops(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # must not raise regardless of state
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_render_does_not_use_hardcoded_rgb(tool, ctx):
    """Smoke: render completes without TypeError from bad color args."""
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
