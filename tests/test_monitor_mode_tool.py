import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.errors import FlintHWUnavailableError
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme
from tools.wifi.monitor_mode import MonitorModeTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool(ctx):
    t = MonitorModeTool()
    yield t
    t.deinit(ctx)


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


def _loaded(tool):
    """Render once (applies worker results) and report whether rows are ready."""
    _render(tool)
    return tool.rows is not None


def _item(tool, name):
    return next(i for i in tool.rows if getattr(i, "name", None) == name)


def test_init_is_fast_and_loads_interfaces(tool, ctx):
    t0 = time.perf_counter()
    tool.init(ctx)
    assert time.perf_counter() - t0 < 0.016
    assert _wait(lambda: _loaded(tool))
    names = [getattr(i, "name", None) for i in tool.rows]
    assert "wlan1" in names
    assert _item(tool, "wlan1").label == "wlan1 USB"
    assert _item(tool, "wlan2").label == "wlan2"
    assert _item(tool, "wlan1").value == "managed"
    assert _item(tool, "wlan2").value == "monitor"


def test_ok_switches_managed_interface_to_monitor(tool, ctx):
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))
    assert tool.rows[0].name == "wlan1"

    assert tool.on_key(ctx, "OK") is None

    assert _wait(lambda: (_render(tool), _item(tool, "wlan1").value == "monitor" and not tool.busy)[1])
    assert {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}["wlan1"] == "monitor"


def test_switch_back_to_managed(tool, ctx):
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))
    tool.on_key(ctx, "DOWN")  # wlan2, already monitor
    tool.on_key(ctx, "OK")
    assert _wait(lambda: (_render(tool), _item(tool, "wlan2").value == "managed" and not tool.busy)[1])
    assert {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}["wlan2"] == "managed"


def test_failure_reverts_value_and_shows_error(tool, ctx, monkeypatch):
    def boom(iface):
        raise FlintHWUnavailableError("flint-iface-monitor failed: kaboom")

    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", boom)
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))

    tool.on_key(ctx, "OK")

    assert _wait(lambda: (_render(tool), not tool.busy)[1])
    item = _item(tool, "wlan1")
    assert item.value == "managed"
    assert "kaboom" in (item.sublabel or "")


def test_keys_ignored_while_switch_in_flight(tool, ctx, monkeypatch):
    import threading
    gate = threading.Event()
    calls = []

    def slow(iface):
        calls.append(iface)
        gate.wait(2)
        return iface

    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", slow)
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))

    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # second press while first is running
    gate.set()
    assert _wait(lambda: (_render(tool), not tool.busy)[1])
    assert calls == ["wlan1"]


def test_detect_slot_refreshes_list(tool, ctx, monkeypatch):
    seen = []
    real = ctx.hal.wifi_interfaces

    def counting():
        seen.append(1)
        return real()

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", counting)
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))
    tool.on_key(ctx, "KEY1")
    assert _wait(lambda: (_render(tool), len(seen) >= 2)[1])


def test_empty_list_shows_hint(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_interfaces", lambda: [])
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))
    assert len(tool.rows) == 1
    assert tool.rows[0].choices is None
    assert "monitor" in (tool.rows[0].sublabel or "").lower()
    assert tool.on_key(ctx, "OK") is None  # nothing to toggle, no crash


def test_listing_error_is_shown(tool, ctx, monkeypatch):
    def boom():
        raise FlintHWUnavailableError("iw dev failed — no wireless subsystem?")

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", boom)
    tool.init(ctx)
    assert _wait(lambda: _loaded(tool))
    assert "iw dev failed" in (tool.rows[0].sublabel or "")


def test_back_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"


def test_render_before_load_does_not_raise(tool, ctx):
    _render(tool)  # init not called yet / still loading


def test_deinit_is_idempotent_and_late_results_are_safe(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)
    time.sleep(0.05)
    _render(tool)


def test_screen_uses_board_slot_geometry(tool, ctx):
    tool.init(ctx)
    assert tool._screen.slot_centers == ctx.capabilities.action_slot_centers
    assert tool._screen.slot_key_labels == ctx.capabilities.action_slot_key_labels
