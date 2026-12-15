"""Settings hub behavior: one tool, four views (Status/Networks/Monitor/Firmware).

The Monitor and Firmware views absorb the old Monitor Mode and NEXMON tools.
See docs/superpowers/specs/2026-12-12-wifi-hub-consolidation-design.md.
"""

import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.prefs import Prefs, PrefsStore
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture(autouse=True)
def _isolated_prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs())


def _wait(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _render(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img, Theme())


def _wait_render(tool, cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        _render(tool)
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def tool(ctx):
    from tools.wifi.wifi_manager import WifiManagerTool
    t = WifiManagerTool()
    t.init(ctx)
    assert _wait(lambda: t._radio_probed and t._firmware_probed)
    yield t
    t.deinit(ctx)


def test_registry_has_settings_hub_and_no_old_tools():
    reg = Registry()
    reg.discover("tools")
    assert reg.get("wifi_manager") is not None
    assert reg.get("nexmon") is None
    assert reg.get("monitor_mode") is None


def test_status_slots_open_each_view(tool, ctx):
    assert tool.current_view == "status"

    tool.on_key(ctx, "KEY2")
    assert tool.current_view == "networks"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"

    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"

    tool.on_key(ctx, "KEY4")
    assert tool.current_view == "firmware"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"


def test_status_shows_loading_instead_of_radio_off_before_probe_finishes(
    ctx, monkeypatch
):
    from flint.display.config import ScaledDraw
    from tools.wifi.wifi_manager import WifiManagerTool

    started = threading.Event()
    release = threading.Event()
    real_status = ctx.hal.wifi_status

    def slow_status():
        started.set()
        release.wait(1.0)
        return real_status()

    monkeypatch.setattr(ctx.hal, "wifi_status", slow_status)
    tool = WifiManagerTool()
    tool.init(ctx)
    assert started.wait(1.0)

    texts = []
    original_text = ScaledDraw.text

    def capture_text(draw, xy, text, *args, **kwargs):
        texts.append(str(text))
        return original_text(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    try:
        _render(tool)
        assert any("Checking radio" in text for text in texts)
        assert not any("RADIO OFF" in text for text in texts)
    finally:
        release.set()
        tool.deinit(ctx)


def test_monitor_lists_adapters_and_toggles_mode(tool, ctx):
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: len(tool._snapshot()["interfaces"]) == 1)
    assert {i["name"] for i in tool._snapshot()["interfaces"]} == {"wlan1"}
    _render(tool)

    before = {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}
    tool.on_key(ctx, "OK")

    def switched():
        now = {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}
        return now["wlan1"] != before["wlan1"]

    assert _wait(switched)


def test_monitor_source_slot_toggles_pref(tool, ctx):
    tool.on_key(ctx, "KEY3")
    tool.on_key(ctx, "KEY1")
    assert PrefsStore.load().monitor_source == "onboard"


def test_monitor_firm_slot_opens_firmware(tool, ctx):
    tool.on_key(ctx, "KEY3")
    tool.on_key(ctx, "KEY3")  # in Monitor, KEY3 is the Firm slot
    assert tool.current_view == "firmware"


def test_firmware_gate_and_back_pops_to_status(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.on_key(ctx, "KEY4")

    assert _wait_render(tool, lambda: tool._firmware_view._view == "activate_warn")
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "status"


def test_firmware_activate_flow(tool, ctx):
    ctx.hal.wifi_nexmon_restore_firmware()
    tool.on_key(ctx, "KEY4")
    assert _wait_render(tool, lambda: tool._firmware_view._view == "activate_warn")

    tool.on_key(ctx, "OK")
    assert _wait_render(tool, lambda: tool._firmware_view._view == "rebooting")
    assert ctx.hal.wifi_nexmon_fw_active() is True
    assert _wait(lambda: getattr(ctx.hal._sys, "reboot_calls", 0) >= 1)


def test_firmware_restore_flow(tool, ctx):
    ctx.hal.wifi_nexmon_activate_firmware()
    tool.on_key(ctx, "KEY4")
    assert _wait_render(tool, lambda: tool._firmware_view._view == "ready")

    tool.on_key(ctx, "KEY1")
    assert tool._firmware_view._view == "restore_warn"
    tool.on_key(ctx, "OK")
    assert _wait_render(tool, lambda: tool._firmware_view._view == "rebooting")
    assert ctx.hal.wifi_nexmon_fw_active() is False
    assert _wait(lambda: getattr(ctx.hal._sys, "reboot_calls", 0) >= 1)


def test_radio_off_stops_onboard_monitor(tool, ctx):
    PrefsStore.save(Prefs(monitor_source="onboard"))
    ctx.hal.wifi_nexmon_activate_firmware()
    ctx.hal.wifi_nexmon_swap(True)
    assert ctx.hal.wifi_nexmon_active() is True

    tool.on_key(ctx, "OK")

    assert _wait(lambda: not ctx.hal.wifi_status()["enabled"])
    assert ctx.hal.wifi_nexmon_active() is False
