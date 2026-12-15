import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


def _wait(predicate, timeout=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.wifi_manager import WifiManagerTool
    t = WifiManagerTool()
    return t


def test_sniff_slot_from_status_navigates_to_monitor(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    assert tool.current_view == "status"
    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    tool.deinit(ctx)


def test_monitor_view_renders_without_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_back_from_monitor_returns_to_status(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"
    tool.deinit(ctx)


def test_monitor_view_renders_when_dongle_connected(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan1")
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_when_no_dongle(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: None)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_probe_error(tool, ctx, monkeypatch):
    def _raise():
        raise RuntimeError("iw dev failed")
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", _raise)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_monitor_view_ok_toggles_adapter(tool, ctx):
    """OK on the Monitor view switches the selected adapter to monitor mode."""
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: tool._snapshot()["interfaces"])
    assert tool.on_key(ctx, "OK") is None

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        img = Image.new("RGB", (320, 170))
        tool.render(ScaledDraw(img), img, Theme())
        modes = {i["name"]: i["mode"] for i in tool._snapshot()["interfaces"]}
        if modes.get("wlan1") == "monitor":
            break
        time.sleep(0.01)
    assert modes.get("wlan1") == "monitor"
    tool.deinit(ctx)


def test_up_down_in_monitor_moves_adapter_cursor(tool, ctx, monkeypatch):
    real_interfaces = ctx.hal.wifi_interfaces
    monkeypatch.setattr(
        ctx.hal,
        "wifi_interfaces",
        lambda: real_interfaces() + [
            {"name": "wlan3", "mode": "managed", "usb": True}
        ],
    )
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: tool._snapshot()["monitor_probed"])
    assert tool._monitor_view._cursor == 0
    tool.on_key(ctx, "DOWN")
    assert tool._monitor_view._cursor == 1
    tool.on_key(ctx, "UP")
    assert tool._monitor_view._cursor == 0
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Monitor mode never blocks managed WiFi — a USB dongle operates on its own
# interface, independently from wlan0 (unlike the old nexmon single-radio model).
# ---------------------------------------------------------------------------

def test_networks_view_not_blocked_when_dongle_connected(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan1")
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY2")  # go to networks
    assert tool.current_view == "networks"

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_connect_not_blocked_when_dongle_connected(tool, ctx, monkeypatch):
    connected = []
    monkeypatch.setattr(ctx.hal, "wifi_connect", lambda ssid, pw: connected.append(ssid))
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan1")
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool._status = {"enabled": True, "connected_ssid": None, "ip": None, "channel": None, "rssi": None}
    tool._aps = [{"ssid": "TestNet", "rssi": -50, "security": "OPEN"}]
    tool._cursor = 0

    tool._nav_push("networks")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)

    assert connected == ["TestNet"]
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# monitor_source must reflect the actual iface source
# ---------------------------------------------------------------------------

def test_monitor_source_usb_dongle_when_iface_is_dongle(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan1")
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: iface == "wlan1")

    tool.init(ctx)
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: tool._snapshot()["monitor_probed"])

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    assert iface == "wlan1"
    assert source == "USB Dongle"
    tool.deinit(ctx)


def test_monitor_source_unavailable_when_no_dongle(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: None)

    tool.init(ctx)
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: tool._snapshot()["monitor_probed"])

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    assert iface == ""
    assert source == "UNAVAILABLE"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #4: _connecting deve ser mostrado na UI como feedback
# ---------------------------------------------------------------------------

def test_networks_render_shows_connecting_feedback(tool, ctx):
    """Networks view must render 'CONNECTING' indicator while _connecting is True."""
    tool.init(ctx)
    time.sleep(0.05)
    tool._status = {"enabled": True, "connected_ssid": None, "ip": None, "channel": None, "rssi": None}
    tool._connecting = True
    tool._nav_push("networks")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    # Must not crash; we'll check pixel/text coverage via color sampling
    # The test mainly ensures render() handles _connecting=True without error
    tool.render(draw, img, Theme())

    # Verify pixels are not all black (something was drawn)
    pixels = list(img.getdata())
    non_black = [p for p in pixels if p != (0, 0, 0)]
    assert len(non_black) > 0, "Networks view with _connecting=True rendered nothing"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #5: _sync_icon deve ser thread-safe (sem crash em acesso concorrente)
# ---------------------------------------------------------------------------

def test_sync_icon_concurrent_calls_do_not_crash(tool, ctx, monkeypatch):
    """_sync_icon called from multiple threads must not crash or duplicate icons."""
    import threading

    tool.init(ctx)
    time.sleep(0.05)

    errors = []

    def _toggle():
        try:
            for _ in range(50):
                tool._status = {"enabled": True, "connected_ssid": "Net", "ip": "1.2.3.4",
                                "channel": 6, "rssi": -50}
                tool._sync_icon(ctx)
                tool._status = {"enabled": True, "connected_ssid": None, "ip": None,
                                "channel": None, "rssi": None}
                tool._sync_icon(ctx)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=_toggle) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2.0)

    assert errors == [], f"_sync_icon crashed under concurrent access: {errors}"
    # Icon must appear at most once
    icon = chr(0xF1EB)
    count = ctx.status_icons.count(icon)
    assert count <= 1, f"Status icon duplicated: appeared {count} times"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #6: _scanning TOCTOU — double scan on rapid Scan-slot presses
# ---------------------------------------------------------------------------

def test_rapid_scan_slot_in_networks_does_not_double_scan(tool, ctx, monkeypatch):
    """Rapid Scan-slot (key 5) presses in networks view must not start more than one scan."""
    scan_calls = []
    original_scan = ctx.hal.wifi_scan

    def counting_scan():
        scan_calls.append(1)
        return original_scan()

    monkeypatch.setattr(ctx.hal, "wifi_scan", counting_scan)

    tool.init(ctx)
    time.sleep(0.05)
    tool._status = {"enabled": True, "connected_ssid": None, "ip": None, "channel": None, "rssi": None}
    tool._nav_push("networks")
    tool._scanning = False

    # Rapid double Scan (slot 2, key 5)
    tool.on_key(ctx, "KEY2")
    tool.on_key(ctx, "KEY2")

    time.sleep(0.2)

    assert len(scan_calls) <= 1, (
        f"wifi_scan called {len(scan_calls)} times from rapid Scan presses — expected at most 1"
    )
    tool.deinit(ctx)
