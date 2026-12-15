import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.prefs import Prefs, PrefsStore
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


def _wait_for(predicate, timeout=1.0):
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


@pytest.fixture(autouse=True)
def _isolated_prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs())


def test_source_slot_toggles_pref_to_onboard(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")  # go to monitor view
    assert tool.on_key(ctx, "KEY1") is None
    assert PrefsStore.load().monitor_source == "onboard"
    tool.deinit(ctx)


def test_source_pref_is_loaded_after_reopening_settings(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    tool.on_key(ctx, "KEY1")
    assert PrefsStore.load().monitor_source == "onboard"
    tool.deinit(ctx)

    from tools.wifi.wifi_manager import WifiManagerTool

    reopened = WifiManagerTool()
    reopened.init(ctx)
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and not reopened._snapshot()["probed"]:
        time.sleep(0.01)

    assert reopened._snapshot()["source_pref"] == "onboard"
    reopened.deinit(ctx)


def test_source_slot_toggles_back_to_dongle(tool, ctx):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    tool.on_key(ctx, "KEY1")
    assert PrefsStore.load().monitor_source == "dongle"
    tool.deinit(ctx)


def test_dongle_source_does_not_query_nexmon_monitor_state(tool, ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: calls.append("nexmon") or False)

    tool.init(ctx)
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    tool.on_key(ctx, "KEY3")
    assert _wait_for(lambda: tool._snapshot()["monitor_probed"])

    assert PrefsStore.load().monitor_source == "dongle"
    assert calls == []
    tool.deinit(ctx)


def test_onboard_pref_fetches_nexmon_state(tool, ctx, monkeypatch):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    time.sleep(0.2)

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    assert iface == "wlan0"
    assert "Onboard" in source


def test_onboard_pref_unavailable_when_firmware_not_active(tool, ctx, monkeypatch):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: False)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    time.sleep(0.2)

    with tool._monitor_lock:
        source = tool._monitor_source
        iface = tool._monitor_iface

    assert iface == ""
    assert source == "UNAVAILABLE"


def test_monitor_view_renders_in_onboard_mode_without_raising(tool, ctx, monkeypatch):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_fw_active", lambda: True)

    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "KEY3")
    time.sleep(0.1)

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())  # must not raise
    tool.deinit(ctx)


def test_initial_probe_skips_optional_monitor_probes(
    tool, ctx, monkeypatch
):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    ctx.hal.wifi_enable()
    ctx.hal.wifi_nexmon_activate_firmware()
    monitor_calls = []

    def unavailable(*_args):
        monitor_calls.append("called")
        raise RuntimeError("Nexmon status unavailable")

    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", unavailable)
    monkeypatch.setattr(ctx.hal, "wifi_interfaces", unavailable)

    tool.init(ctx)
    assert _wait_for(
        lambda: tool._snapshot().get("radio_probed")
        and tool._snapshot().get("firmware_probed")
    )

    state = tool._snapshot()
    assert state["status"]["enabled"] is True
    assert state["fw_active"] is True
    assert state["monitor_probed"] is False
    assert monitor_calls == []


def test_monitor_probe_error_does_not_hide_firmware_restore(tool, ctx):
    from pixie.keys import KEY1
    from tools.wifi._firmware_view import FirmwareView

    view = FirmwareView()
    state = {
        "firmware_probed": True,
        "firmware_error": None,
        "fw_active": True,
        "pending_reboot": False,
        "monitor_error": "nexutil status timed out",
    }

    view.apply(state)
    assert view._view == "ready"

    view.on_key(ctx, KEY1, state, lambda: None)
    assert view._view == "restore_warn"


def test_onboard_monitor_uses_nexmon_status_without_iw_or_generic_toggle(
    tool, ctx, monkeypatch
):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    ctx.hal.wifi_enable()
    ctx.hal.wifi_nexmon_activate_firmware()
    nexmon_calls = []
    interface_calls = []
    generic_toggle_calls = []

    def monitor_active():
        nexmon_calls.append(True)
        return True

    def enumerate_interfaces():
        interface_calls.append(True)
        return [{"name": "wlan0", "mode": "managed", "usb": False}]

    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", monitor_active)
    monkeypatch.setattr(ctx.hal, "wifi_interfaces", enumerate_interfaces)
    monkeypatch.setattr(
        ctx.hal, "wifi_monitor_mode", lambda iface: generic_toggle_calls.append(iface)
    )
    monkeypatch.setattr(
        ctx.hal, "wifi_disable_monitor_mode", lambda iface: generic_toggle_calls.append(iface)
    )

    tool.init(ctx)
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    tool.on_key(ctx, "KEY3")
    assert _wait_for(lambda: tool._snapshot()["monitor_probed"])

    state = tool._snapshot()
    assert state["monitor_on"] is True
    assert state["monitor_iface"] == "wlan0"
    assert nexmon_calls == [True]
    assert interface_calls == []

    tool.on_key(ctx, "OK")
    assert generic_toggle_calls == []
    tool.deinit(ctx)


def test_source_change_during_monitor_probe_retries_latest_source(
    tool, ctx, monkeypatch
):
    ctx.hal.wifi_enable()
    ctx.hal.wifi_nexmon_activate_firmware()
    entered = threading.Event()
    release = threading.Event()
    interface_calls = []
    nexmon_calls = []

    def slow_interfaces():
        interface_calls.append(True)
        if len(interface_calls) == 1:
            entered.set()
            release.wait(1.0)
        return [{"name": "wlan1", "mode": "managed", "usb": True}]

    def monitor_active():
        nexmon_calls.append(True)
        return True

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", slow_interfaces)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", monitor_active)

    tool.init(ctx)
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    tool.on_key(ctx, "KEY3")
    assert entered.wait(1.0)

    tool.on_key(ctx, "KEY1")
    pending_state = tool._snapshot()
    assert pending_state["source_pref"] == "onboard"
    assert pending_state["monitor_probed"] is False
    release.set()

    assert _wait_for(
        lambda: tool._snapshot()["monitor_probed"]
        and tool._snapshot()["source_pref"] == "onboard"
        and tool._snapshot()["monitor_on"] is True
    )
    assert len(interface_calls) == 1
    assert nexmon_calls == [True]
    tool.deinit(ctx)


def test_leaving_monitor_before_core_probe_finishes_cancels_pending_monitor_probe(
    tool, ctx, monkeypatch
):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    ctx.hal.wifi_enable()
    entered = threading.Event()
    release = threading.Event()
    monitor_called = threading.Event()
    real_status = ctx.hal.wifi_status

    def slow_status():
        entered.set()
        release.wait(1.0)
        return real_status()

    def monitor_active():
        monitor_called.set()
        return False

    monkeypatch.setattr(ctx.hal, "wifi_status", slow_status)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", monitor_active)

    tool.init(ctx)
    assert entered.wait(1.0)
    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"

    release.set()
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    assert not monitor_called.wait(0.1)
    tool.deinit(ctx)


def test_late_monitor_probe_cannot_overwrite_reopened_manager_state(
    tool, ctx, monkeypatch
):
    ctx.hal.wifi_enable()
    ctx.hal.wifi_nexmon_activate_firmware()
    entered = threading.Event()
    release = threading.Event()

    def slow_interfaces():
        entered.set()
        release.wait(1.0)
        return [{"name": "wlan1", "mode": "managed", "usb": True}]

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", slow_interfaces)
    monkeypatch.setattr(ctx.hal, "wifi_nexmon_active", lambda: True)

    tool.init(ctx)
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    tool.on_key(ctx, "KEY3")
    assert entered.wait(1.0)
    tool.deinit(ctx)

    PrefsStore.save(Prefs(monitor_source="onboard"))
    tool.init(ctx)
    assert _wait_for(lambda: tool._radio_probed and tool._firmware_probed)
    tool.on_key(ctx, "KEY3")
    assert _wait_for(
        lambda: tool._snapshot()["monitor_probed"]
        and tool._snapshot()["source_pref"] == "onboard"
        and tool._snapshot()["monitor_on"] is True
    )

    release.set()
    assert not _wait_for(
        lambda: tool._snapshot()["source_pref"] == "dongle", timeout=0.1
    )
    tool.deinit(ctx)
