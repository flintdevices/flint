import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT


def _make_draw():
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    return draw, img


# ---------------------------------------------------------------------------
# render_no_monitor screen utility tests
# ---------------------------------------------------------------------------

def test_render_no_monitor_does_not_raise():
    from flint.ui.monitor_unavailable import render_no_monitor
    from flint.ui.theme import Theme
    draw, img = _make_draw()
    render_no_monitor(draw, img, Theme())  # must not raise


def test_render_no_monitor_draws_to_image():
    from flint.ui.monitor_unavailable import render_no_monitor
    from flint.ui.theme import Theme
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    render_no_monitor(draw, img, Theme())
    pixels = list(img.getdata())
    assert any(p != (0, 0, 0) for p in pixels)


# ---------------------------------------------------------------------------
# wifi_deauth tool guard tests
# ---------------------------------------------------------------------------

def _make_ctx_no_monitor():
    hal = get_hal()
    caps_no_mon = DeviceCapabilities(
        has_keyboard=False, display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT, has_monitor_mode=False
    )
    hal._caps = caps_no_mon
    return FlintContext(hal=hal)


def test_deauth_no_monitor_init_is_fast():
    from tools.wifi.wifi_deauth import WifiDeauth

    ctx = _make_ctx_no_monitor()

    tool = WifiDeauth()
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.016
    assert tool._no_monitor is True
    tool.deinit(ctx)


def test_deauth_no_monitor_back_key_exits():
    from tools.wifi.wifi_deauth import WifiDeauth

    ctx = _make_ctx_no_monitor()

    tool = WifiDeauth()
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    assert tool.on_key(ctx, "OK") is None
    tool.deinit(ctx)


def test_deauth_no_monitor_render_does_not_raise():
    from tools.wifi.wifi_deauth import WifiDeauth

    ctx = _make_ctx_no_monitor()

    tool = WifiDeauth()
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# beacon_monitor tool guard tests
# ---------------------------------------------------------------------------

def test_beacon_no_monitor_init_is_fast():
    from tools.wifi.beacon_monitor import BeaconMonitor

    ctx = _make_ctx_no_monitor()

    tool = BeaconMonitor()
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.016
    assert tool._no_monitor is True
    tool.deinit(ctx)


def test_beacon_no_monitor_back_key_exits():
    from tools.wifi.beacon_monitor import BeaconMonitor

    ctx = _make_ctx_no_monitor()

    tool = BeaconMonitor()
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    assert tool.on_key(ctx, "OK") is None
    tool.deinit(ctx)


def test_beacon_no_monitor_render_does_not_raise():
    from tools.wifi.beacon_monitor import BeaconMonitor

    ctx = _make_ctx_no_monitor()

    tool = BeaconMonitor()
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise
    tool.deinit(ctx)
