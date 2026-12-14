from __future__ import annotations

import threading
import time

from PIL import Image

from flint.hal.mock.wifi import MockWifiHAL


# ---------------------------------------------------------------------------
# Minimal context stub
# ---------------------------------------------------------------------------

class _Caps:
    has_keyboard = True
    display_width = 320
    display_height = 170
    action_slot_centers = (49, 105, 161, 217, 273)
    action_slot_key_labels = ("4", "5", "6", "7", "8")


class _HAL:
    def __init__(self):
        self._wifi = MockWifiHAL()

    def wifi_status(self):                   return self._wifi.status()
    def wifi_enable(self):                   return self._wifi.enable()
    def wifi_disable(self):                  return self._wifi.disable()
    def wifi_scan(self):                     return self._wifi.scan()
    def wifi_connect(self, ssid, password):  return self._wifi.connect(ssid, password)
    def wifi_disconnect(self):               return self._wifi.disconnect()
    def wifi_monitor_iface(self):            return self._wifi.monitor_iface()
    def wifi_interfaces(self):               return self._wifi.interfaces()
    def wifi_nexmon_fw_active(self):         return self._wifi.nexmon_fw_active()
    def wifi_nexmon_activation_pending_reboot(self):
        return self._wifi.nexmon_activation_pending_reboot()
    def wifi_nexmon_active(self):            return self._wifi.nexmon_active()
    def capabilities(self):                  return _Caps()


class _Ctx:
    def __init__(self):
        self.hal = _HAL()
        self.status_icons: list = []
        self.capabilities = _Caps()


def _make_draw():
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    return ScaledDraw(img), img


def _make_tool(ctx=None):
    from tools.wifi.wifi_manager import WifiManagerTool
    tool = WifiManagerTool()
    if ctx is None:
        ctx = _Ctx()
    tool.init(ctx)
    for _ in range(20):
        if tool._radio_probed and tool._firmware_probed:
            break
        time.sleep(0.05)
    return tool, ctx


# ---------------------------------------------------------------------------
# Task 2: init / deinit / STATUS render
# ---------------------------------------------------------------------------

def test_init_fetches_status():
    tool, ctx = _make_tool()
    assert tool._status is not None
    assert "enabled" in tool._status


def test_wifi_status_has_channel_rssi_keys():
    from flint.hal.mock.wifi import MockWifiHAL
    h = MockWifiHAL()
    s = h.status()
    assert "channel" in s
    assert "rssi" in s
    assert s["channel"] is None   # not connected
    assert s["rssi"] is None


def test_wifi_status_returns_channel_rssi_when_connected():
    from flint.hal.mock.wifi import MockWifiHAL
    h = MockWifiHAL()
    h.connect("FlintLab", "pw")
    s = h.status()
    assert s["channel"] == 6       # FlintLab is on ch6 in _MOCK_APS
    assert s["rssi"] is not None
    assert s["rssi"] < 0           # dBm is negative


def test_render_status_view():
    tool, ctx = _make_tool()
    draw, img = _make_draw()
    tool.render(draw, img)


def test_status_view_renders_when_connected_with_channel():
    tool, ctx = _make_tool()
    tool._status = {
        "enabled": True,
        "connected_ssid": "MyNet",
        "ip": "10.0.0.1",
        "channel": 36,
        "rssi": -52,
    }
    tool._monitor_source = "USB Dongle"
    tool._monitor_iface = "wlan1mon"
    draw, img = _make_draw()
    tool.render(draw, img)


def test_status_view_renders_radio_off():
    tool, ctx = _make_tool()
    tool._status = {
        "enabled": False,
        "connected_ssid": None,
        "ip": None,
        "channel": None,
        "rssi": None,
    }
    draw, img = _make_draw()
    tool.render(draw, img)


def test_status_view_renders_no_monitor():
    tool, ctx = _make_tool()
    tool._status = {
        "enabled": True,
        "connected_ssid": None,
        "ip": None,
        "channel": None,
        "rssi": None,
    }
    tool._monitor_source = "UNAVAILABLE"
    tool._monitor_iface = ""
    draw, img = _make_draw()
    tool.render(draw, img)


def test_deinit_is_idempotent():
    tool, ctx = _make_tool()
    ctx2 = _Ctx()
    tool.deinit(ctx2)
    tool.deinit(ctx2)


# ---------------------------------------------------------------------------
# Task 3: NETWORKS render
# ---------------------------------------------------------------------------

def test_render_networks_view():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    tool._aps = [
        {"ssid": "TestNet", "rssi": -50, "security": "WPA2"},
        {"ssid": "OpenNet", "rssi": -60, "security": "OPEN"},
    ]
    draw, img = _make_draw()
    tool.render(draw, img)


def test_render_networks_view_radio_off():
    tool, ctx = _make_tool()
    ctx.hal._wifi.disable()
    tool._status = ctx.hal.wifi_status()
    tool._nav_init("status")
    tool._nav_push("networks")
    draw, img = _make_draw()
    tool.render(draw, img)


def test_networks_shows_loading_not_radio_off_before_initial_status(
    monkeypatch,
):
    from tools.wifi.wifi_manager import WifiManagerTool
    from flint.display.config import ScaledDraw

    ctx = _Ctx()
    tool = WifiManagerTool()
    started = threading.Event()
    release = threading.Event()
    real_status = ctx.hal.wifi_status

    def slow_status():
        started.set()
        release.wait(1.0)
        return real_status()

    monkeypatch.setattr(ctx.hal, "wifi_status", slow_status)
    tool.init(ctx)
    assert started.wait(1.0)
    tool.on_key(ctx, "KEY2")

    texts = []
    original_text = ScaledDraw.text

    def capture_text(draw, xy, text, *args, **kwargs):
        texts.append(str(text))
        return original_text(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    try:
        draw, img = _make_draw()
        tool.render(draw, img)
        assert any("Checking radio" in text for text in texts)
        assert not any("RADIO IS OFF" in text for text in texts)
    finally:
        release.set()
        tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Task 4: view switching + radio toggle
# ---------------------------------------------------------------------------

def test_navigate_to_networks():
    tool, ctx = _make_tool()
    assert tool.current_view == "status"
    tool.on_key(ctx, "KEY2")
    assert tool.current_view == "networks"


def test_navigate_to_networks_triggers_scan():
    tool, ctx = _make_tool()
    tool._status = {"enabled": True, "connected_ssid": None, "ip": None}
    calls = []
    real_scan = ctx.hal.wifi_scan
    ctx.hal.wifi_scan = lambda: (calls.append(1), real_scan())[1]
    tool.on_key(ctx, "KEY2")
    for _ in range(20):
        if calls:
            break
        time.sleep(0.05)
    assert calls


def test_navigate_back_to_status():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    tool.on_key(ctx, "LEFT")
    assert tool.current_view == "status"


def test_toggle_disables_radio():
    tool, ctx = _make_tool()
    ctx.hal._wifi._enabled = True
    tool._status = ctx.hal.wifi_status()
    tool.on_key(ctx, "OK")
    for _ in range(20):
        if not tool._radio_busy:
            break
        time.sleep(0.05)
    assert not tool._status["enabled"]


def test_toggle_enables_radio():
    tool, ctx = _make_tool()
    ctx.hal._wifi.disable()
    tool._status = ctx.hal.wifi_status()
    tool.on_key(ctx, "OK")
    for _ in range(20):
        if not tool._radio_busy:
            break
        time.sleep(0.05)
    assert tool._status["enabled"]


# ---------------------------------------------------------------------------
# Task 5: connect / disconnect / scan / error
# ---------------------------------------------------------------------------

def test_connect_open_network():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    tool._aps = [{"ssid": "OpenNet", "rssi": -60, "security": "OPEN"}]
    tool._cursor = 0
    tool.on_key(ctx, "OK")
    for _ in range(20):
        if not tool._connecting:
            break
        time.sleep(0.05)
    assert tool._status.get("connected_ssid") == "OpenNet"


def test_connect_secured_opens_editor():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    tool._aps = [{"ssid": "SecureNet", "rssi": -60, "security": "WPA2"}]
    tool._cursor = 0
    tool.on_key(ctx, "OK")
    assert tool._editor is not None
    assert tool._pending_ap is not None


def test_disconnect_opens_modal():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    ctx.hal._wifi._connected_ssid = "FlintLab"
    tool._status = ctx.hal.wifi_status()
    tool._aps = [{"ssid": "FlintLab", "rssi": -45, "security": "WPA2"}]
    tool._cursor = 0
    tool.on_key(ctx, "OK")
    assert tool._modal is not None
    assert tool._modal.active


def test_networks_view_radio_off():
    tool, ctx = _make_tool()
    tool._nav_init("status")
    tool._nav_push("networks")
    ctx.hal._wifi.disable()
    tool._status = ctx.hal.wifi_status()
    tool.on_key(ctx, "OK")


def test_error_displayed_on_connect_fail():
    tool, ctx = _make_tool()

    def bad_connect(ssid, password):
        raise RuntimeError("auth failure")

    ctx.hal.wifi_connect = bad_connect
    tool._nav_init("status")
    tool._nav_push("networks")
    tool._aps = [{"ssid": "BadNet", "rssi": -60, "security": "OPEN"}]
    tool._cursor = 0
    tool.on_key(ctx, "OK")
    for _ in range(20):
        if not tool._connecting:
            break
        time.sleep(0.05)
    assert tool._error is not None
    assert "auth failure" in tool._error


def test_repeated_radio_toggle_does_not_start_concurrent_hal_operations(
    monkeypatch,
):
    tool, ctx = _make_tool()
    ctx.hal.wifi_enable()
    tool._status = ctx.hal.wifi_status()

    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    calls = []
    real_disable = ctx.hal.wifi_disable

    def slow_disable():
        calls.append("disable")
        entered.set()
        release.wait(1.0)
        real_disable()
        finished.set()

    monkeypatch.setattr(ctx.hal, "wifi_disable", slow_disable)

    tool.on_key(ctx, "OK")
    assert entered.wait(1.0)
    tool.on_key(ctx, "KEY1")
    release.set()
    assert finished.wait(1.0)
    time.sleep(0.05)

    assert calls == ["disable"]


def test_radio_toggle_is_ignored_until_initial_status_is_known(monkeypatch):
    from tools.wifi.wifi_manager import WifiManagerTool

    ctx = _Ctx()
    tool = WifiManagerTool()
    started = threading.Event()
    release = threading.Event()
    calls = []
    real_status = ctx.hal.wifi_status

    def slow_status():
        started.set()
        release.wait(1.0)
        return real_status()

    monkeypatch.setattr(ctx.hal, "wifi_status", slow_status)
    monkeypatch.setattr(ctx.hal, "wifi_enable", lambda: calls.append("enable"))
    monkeypatch.setattr(ctx.hal, "wifi_disable", lambda: calls.append("disable"))

    tool.init(ctx)
    assert started.wait(1.0)
    tool.on_key(ctx, "OK")
    assert calls == []

    release.set()
    for _ in range(20):
        if tool._radio_probed:
            break
        time.sleep(0.05)
    assert tool._radio_probed
    tool.deinit(ctx)


def test_network_scan_does_not_start_while_radio_transition_is_busy(monkeypatch):
    tool, ctx = _make_tool()
    ctx.hal.wifi_enable()
    tool._status = ctx.hal.wifi_status()

    entered = threading.Event()
    release = threading.Event()
    scan_started = threading.Event()
    real_disable = ctx.hal.wifi_disable

    def slow_disable():
        entered.set()
        release.wait(1.0)
        real_disable()

    def scan():
        scan_started.set()
        return []

    monkeypatch.setattr(ctx.hal, "wifi_disable", slow_disable)
    monkeypatch.setattr(ctx.hal, "wifi_scan", scan)

    tool.on_key(ctx, "OK")
    assert entered.wait(1.0)
    tool.on_key(ctx, "KEY2")

    try:
        assert not scan_started.wait(0.1)
    finally:
        release.set()
        tool.deinit(ctx)
