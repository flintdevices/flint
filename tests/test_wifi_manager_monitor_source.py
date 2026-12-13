import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.prefs import Prefs, PrefsStore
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

    tool._probe_all(ctx)

    assert PrefsStore.load().monitor_source == "dongle"
    assert calls == []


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
