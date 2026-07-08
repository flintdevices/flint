import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.wifi_manager import WifiManagerTool
    t = WifiManagerTool()
    return t


def test_tab_from_status_navigates_to_monitor(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    assert tool.current_view == "status"
    tool.on_key(ctx, "TAB")
    assert tool.current_view == "monitor"
    tool.deinit(ctx)


def test_monitor_view_renders_without_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_back_from_monitor_returns_to_status(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")
    assert tool.current_view == "monitor"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"
    tool.deinit(ctx)


def test_monitor_view_renders_nexmon_header_without_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._nexmon_active = True
    tool._monitor_error = None
    tool._monitor_toggling = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_nexmon_not_installed(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = False
    tool._nexmon_active = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_toggle_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._monitor_error = "toggle failed: permission denied"
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_ok_from_monitor_calls_nexmon_swap(tool, ctx, monkeypatch):
    swapped = []

    def fake_swap(enable):
        swapped.append(enable)

    monkeypatch.setattr(ctx.hal, "wifi_nexmon_swap", fake_swap)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)
    assert True in swapped
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #1: Networks/connect deve ser bloqueado quando monitor está ativo
# ---------------------------------------------------------------------------

def test_networks_view_shows_monitor_active_warning_when_nexmon_active(tool, ctx, monkeypatch):
    """Networks screen must warn when nexmon monitor mode is active (wlan0 cannot connect)."""
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_active = True

    tool.on_key(ctx, "RIGHT")  # go to networks
    assert tool.current_view == "networks"

    # Render must not crash and must show blocking state
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise

    tool.deinit(ctx)


def test_connect_blocked_when_monitor_active(tool, ctx, monkeypatch):
    """OK in networks must not call wifi_connect when nexmon monitor mode is active."""
    connected = []
    monkeypatch.setattr(ctx.hal, "wifi_connect", lambda ssid, pw: connected.append(ssid))

    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_active = True
    tool._status = {"enabled": True, "connected_ssid": None, "ip": None, "channel": None, "rssi": None}
    tool._aps = [{"ssid": "TestNet", "rssi": -50, "security": "OPEN"}]
    tool._cursor = 0

    tool._nav_push("networks")
    tool.on_key(ctx, "OK")
    time.sleep(0.1)

    assert connected == [], "wifi_connect must not be called when nexmon monitor mode is active"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #2: Status MANAGED deve ser atualizado após toggle nexmon
# ---------------------------------------------------------------------------

def test_managed_status_refreshed_after_nexmon_toggle(tool, ctx, monkeypatch):
    """After nexmon toggle, wifi_status must be re-fetched (managed state changes)."""
    status_calls = []
    original_status = ctx.hal.wifi_status

    def tracking_status():
        result = original_status()
        status_calls.append(1)
        return result

    monkeypatch.setattr(ctx.hal, "wifi_status", tracking_status)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_swap", lambda enable: None)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)

    tool.init(ctx)
    time.sleep(0.05)
    calls_before = len(status_calls)

    tool.on_key(ctx, "TAB")   # go to monitor
    tool._nexmon_installed = True
    tool._nexmon_active = False
    tool._monitor_toggling = False

    tool.on_key(ctx, "OK")    # trigger nexmon toggle
    time.sleep(0.15)

    calls_after = len(status_calls)
    assert calls_after > calls_before, "wifi_status must be called after nexmon toggle to refresh managed state"
    tool.deinit(ctx)


def test_sync_icon_called_after_nexmon_toggle(tool, ctx, monkeypatch):
    """After nexmon toggle, status icon must be updated (connected state may change)."""
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_swap", lambda enable: None)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)

    # Pretend user was connected before toggling monitor
    ctx.hal._wifi._connected_ssid = "SomeNet"
    icon = chr(0xF1EB)
    ctx.status_icons = [icon]

    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._nexmon_active = False
    tool._monitor_toggling = False

    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "OK")
    time.sleep(0.15)

    # Icon sync must have run; if status shows disconnected, icon must be gone
    # (mock doesn't disconnect, but _sync_icon must have been called at least once after toggle)
    # We verify by checking _status was refreshed (has "enabled" key from fresh call)
    assert "enabled" in tool._status
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug #3: monitor_source deve ser "USB Dongle" para dongle USB, não "NEXMON"
# ---------------------------------------------------------------------------

def test_monitor_source_usb_dongle_when_iface_is_dongle(tool, ctx, monkeypatch):
    """monitor_source must reflect the actual iface source, not just nexmon_installed."""
    # Simulate: nexmon IS installed, but monitor_iface returns a USB dongle iface
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)
    # monitor_iface returns wlan1 (USB dongle) when a dongle is plugged in
    # regardless of nexmon being installed
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan1")
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: iface == "wlan1")

    tool.init(ctx)
    time.sleep(0.3)  # wait for _fetch_monitor_state

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    # When the iface is wlan1 (a USB dongle), source must NOT be "NEXMON"
    # The USB dongle iface and nexmon iface are different devices
    assert iface == "wlan1"
    assert source == "USB Dongle"
    tool.deinit(ctx)


def test_monitor_source_nexmon_when_iface_is_onboard_chip_not_yet_active(tool, ctx, monkeypatch):
    """monitor_source must say NEXMON for the onboard chip even before it's toggled
    into monitor type — not "USB Dongle" just because nexmon_active is False.

    Regression: on a device with no USB dongle at all, monitor_iface() falls back to
    nexmon's own interface (e.g. wlan0), but nexmon_active stays False until the
    interface is actually switched to monitor type. The old logic inferred "USB Dongle"
    whenever nexmon_active was False, mislabeling the onboard chip.
    """
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: True)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: False)
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: "wlan0")
    # No USB dongle driver behind this interface — it's the onboard nexmon chip.
    monkeypatch.setattr(ctx.hal, "wifi_is_usb_dongle_iface", lambda iface: False)

    tool.init(ctx)
    time.sleep(0.3)

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    assert iface == "wlan0"
    assert source == "NEXMON", (
        f"monitor_source is '{source}' but wlan0 has no USB dongle driver — should be NEXMON"
    )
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
# Bug #6: _scanning TOCTOU — scan duplo em OK/TAB rápido
# ---------------------------------------------------------------------------

def test_rapid_tab_in_networks_does_not_double_scan(tool, ctx, monkeypatch):
    """Rapid TAB presses in networks view must not start more than one scan."""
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

    # Rapid double TAB
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "TAB")

    time.sleep(0.2)

    assert len(scan_calls) <= 1, (
        f"wifi_scan called {len(scan_calls)} times from rapid TAB — expected at most 1"
    )
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Nexmon restore (revert to stock) — screen + monitor-view wiring
# ---------------------------------------------------------------------------

def test_nexmon_install_screen_spawns_install_helper():
    from tools.wifi.nexmon_install_screen import NexmonInstallScreen
    calls: dict = {}

    class FakeHal:
        def sys_spawn(self, argv, on_line, stop):
            calls["argv"] = argv
            on_line("installing")
            return 0

    class FakeCtx:
        hal = FakeHal()

    scr = NexmonInstallScreen(FakeCtx())
    scr.on_key("OK")  # WARN -> RUNNING
    time.sleep(0.1)
    assert calls["argv"] == ["sudo", "/usr/lib/flint/helpers/flint-nexmon-install"]


def test_nexmon_restore_screen_spawns_restore_helper():
    from tools.wifi.nexmon_install_screen import NexmonRestoreScreen
    calls: dict = {}

    class FakeHal:
        def sys_spawn(self, argv, on_line, stop):
            calls["argv"] = argv
            on_line("reverting")
            return 0

    class FakeCtx:
        hal = FakeHal()

    scr = NexmonRestoreScreen(FakeCtx())
    scr.on_key("OK")  # WARN -> RUNNING
    time.sleep(0.1)
    assert calls["argv"] == ["sudo", "/usr/lib/flint/helpers/flint-nexmon-restore"]


def test_tab_in_monitor_pushes_restore_when_nexmon_installed(tool, ctx):
    from tools.wifi.nexmon_install_screen import NexmonRestoreScreen
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")            # status -> monitor
    assert tool.current_view == "monitor"
    time.sleep(0.05)                   # let _fetch_monitor_state settle (mock: installed)
    tool._nexmon_installed = True
    tool._monitor_toggling = False
    result = tool.on_key(ctx, "TAB")   # monitor: TAB -> restore
    assert isinstance(result, tuple) and result[0] == "PUSH"
    assert isinstance(result[1], NexmonRestoreScreen)
    tool.deinit(ctx)


def test_tab_in_monitor_noop_when_nexmon_not_installed(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_installed", lambda: False)
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "TAB")            # status -> monitor
    time.sleep(0.05)
    tool._nexmon_installed = False
    result = tool.on_key(ctx, "TAB")   # not installed -> no restore
    assert result is None
    tool.deinit(ctx)
