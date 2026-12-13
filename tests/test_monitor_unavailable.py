import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _make_draw():
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    return draw, img


def _wait_for(predicate, timeout=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


# ---------------------------------------------------------------------------
# render_no_monitor screen utility tests
# ---------------------------------------------------------------------------

def test_render_no_monitor_does_not_raise():
    from flint.ui.monitor_unavailable import render_no_monitor
    from flint.ui.theme import Theme
    draw, img = _make_draw()
    render_no_monitor(draw, img, Theme())  # must not raise


def test_render_no_monitor_checking_state_does_not_raise():
    from flint.ui.monitor_unavailable import render_no_monitor
    from flint.ui.theme import Theme
    draw, img = _make_draw()
    render_no_monitor(draw, img, Theme(), checking=True)  # must not raise


def test_render_no_monitor_draws_to_image():
    from flint.ui.monitor_unavailable import render_no_monitor
    from flint.ui.theme import Theme
    img = Image.new("RGB", (320, 170), (0, 0, 0))
    draw = ScaledDraw(img)
    render_no_monitor(draw, img, Theme())
    pixels = list(img.getdata())
    assert any(p != (0, 0, 0) for p in pixels)


def test_render_no_monitor_shows_check_again_and_exit_hints():
    from flint.ui.monitor_unavailable import _BODY
    assert not any("nexmon" in line.lower() for line in _BODY)


def test_no_monitor_alternative_body_explains_how_to_select_nexmon():
    from flint.ui.monitor_unavailable import _NEXMON_ALTERNATIVE_BODY
    assert any("Nexmon" in line for line in _NEXMON_ALTERNATIVE_BODY)
    assert any("Source (key 4)" in line for line in _NEXMON_ALTERNATIVE_BODY)


# ---------------------------------------------------------------------------
# MonitorGate unit tests
# ---------------------------------------------------------------------------

class _FakeHal:
    def __init__(self, iface):
        self._iface = iface

    def wifi_monitor_iface(self):
        return self._iface


class _FakeCtx:
    def __init__(self, iface):
        self.hal = _FakeHal(iface)


def test_gate_blocked_by_default_before_check_resolves():
    from flint.ui.monitor_unavailable import MonitorGate
    gate = MonitorGate()
    assert gate.blocked is True


def test_gate_unblocks_when_dongle_present():
    from flint.ui.monitor_unavailable import MonitorGate
    gate = MonitorGate()
    gate.check(_FakeCtx("wlan1"))
    assert _wait_for(lambda: gate.blocked is False)


def test_gate_stays_blocked_when_no_dongle():
    from flint.ui.monitor_unavailable import MonitorGate
    gate = MonitorGate()
    gate.check(_FakeCtx(None))
    assert _wait_for(lambda: gate._available is False)
    assert gate.blocked is True


def test_gate_back_key_exits():
    from flint.ui.monitor_unavailable import MonitorGate
    gate = MonitorGate()
    assert gate.on_key(_FakeCtx(None), "BACK") == "BACK"


def test_gate_ok_key_rechecks():
    from flint.ui.monitor_unavailable import MonitorGate
    ctx = _FakeCtx(None)
    gate = MonitorGate()
    gate.check(ctx)
    assert _wait_for(lambda: gate._available is False)

    ctx.hal._iface = "wlan1"  # simulate the user plugging in a dongle
    assert gate.on_key(ctx, "OK") is None
    assert _wait_for(lambda: gate.blocked is False)


# ---------------------------------------------------------------------------
# wifi_deauth / beacon_monitor tool gate integration
# ---------------------------------------------------------------------------

def _make_ctx_no_monitor():
    hal = get_hal()
    hal._wifi.monitor_iface = lambda: None
    return FlintContext(hal=hal)


def test_deauth_no_monitor_init_is_fast():
    from tools.wifi.wifi_deauth import WifiDeauth

    ctx = _make_ctx_no_monitor()

    tool = WifiDeauth()
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.016
    assert tool._gate.blocked is True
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
    assert tool._gate.blocked is True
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


def test_deauth_recovers_once_dongle_confirmed():
    from tools.wifi.wifi_deauth import WifiDeauth

    ctx = _make_ctx_no_monitor()
    tool = WifiDeauth()
    tool.init(ctx)
    assert _wait_for(lambda: tool._gate._available is False)

    ctx.hal._wifi.monitor_iface = lambda: "wlan1"
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: tool._gate.blocked is False)
    tool.deinit(ctx)
