import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.errors import FlintHWUnavailableError
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme
from tools.wifi.wifi_manager import WifiManagerTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool(ctx):
    t = WifiManagerTool()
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
    return img


def _wait_probe(tool):
    assert _wait(lambda: tool._probed and not tool._scanning)


def _open_monitor(tool, ctx):
    tool.init(ctx)
    _wait_probe(tool)
    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    assert _wait(lambda: tool._snapshot()["monitor_probed"])
    _render(tool)


def test_monitor_view_shows_loading_while_adapter_probe_is_pending(
    tool, ctx, monkeypatch
):
    entered = threading.Event()
    release = threading.Event()

    def slow_interfaces():
        entered.set()
        release.wait(1.0)
        return []

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", slow_interfaces)
    tool.init(ctx)
    _wait_probe(tool)
    tool.on_key(ctx, "KEY3")
    assert entered.wait(1.0)

    texts = []
    original_text = ScaledDraw.text

    def capture_text(draw, xy, text, *args, **kwargs):
        texts.append(str(text))
        return original_text(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    try:
        _render(tool)
        assert any("Checking monitor" in text for text in texts)
        assert not any("plug in a dongle" in text for text in texts)
    finally:
        release.set()
        tool.deinit(ctx)


def _modes(tool):
    return {i["name"]: i.get("mode") for i in tool._snapshot()["interfaces"]}


def _wait_mode(tool, name, mode, timeout=2.0):
    def cond():
        _render(tool)
        return _modes(tool).get(name) == mode

    assert _wait(cond, timeout), f"{name} never reached {mode!r}: {_modes(tool)}"


def test_init_is_fast_and_loads_interfaces(tool, ctx):
    t0 = time.perf_counter()
    tool.init(ctx)
    assert time.perf_counter() - t0 < 0.016
    _wait_probe(tool)
    tool.on_key(ctx, "KEY3")
    assert _wait(lambda: tool._snapshot()["monitor_probed"])
    ifaces = {i["name"]: i for i in tool._snapshot()["interfaces"]}
    assert set(ifaces) == {"wlan1"}
    assert ifaces["wlan1"].get("usb") is True
    assert ifaces["wlan1"].get("mode") == "managed"


def test_ok_switches_managed_interface_to_monitor(tool, ctx):
    _open_monitor(tool, ctx)
    assert tool._monitor_view._cursor == 0
    assert _modes(tool)["wlan1"] == "managed"

    assert tool.on_key(ctx, "OK") is None

    _wait_mode(tool, "wlan1", "monitor")
    assert {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}["wlan1"] == "monitor"


def test_usb_monitor_toggle_waits_while_radio_transition_is_busy(
    tool, ctx, monkeypatch
):
    calls = []
    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", lambda iface: calls.append(iface))
    _open_monitor(tool, ctx)
    tool._radio_busy = True

    tool.on_key(ctx, "OK")

    assert calls == []
    tool._radio_busy = False


def test_monitor_view_explains_when_radio_transition_blocks_controls(
    tool, ctx, monkeypatch
):
    _open_monitor(tool, ctx)
    tool._radio_busy = True
    texts = []
    original_text = ScaledDraw.text

    def capture_text(draw, xy, text, *args, **kwargs):
        texts.append(str(text))
        return original_text(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ScaledDraw, "text", capture_text)
    try:
        _render(tool)
        assert any("Radio updating" in text for text in texts)
    finally:
        tool._radio_busy = False


def test_switch_back_to_managed(tool, ctx):
    _open_monitor(tool, ctx)
    tool.on_key(ctx, "OK")
    _wait_mode(tool, "wlan1", "monitor")
    tool.on_key(ctx, "OK")
    _wait_mode(tool, "wlan1", "managed")
    assert {i["name"]: i["mode"] for i in ctx.hal.wifi_interfaces()}["wlan1"] == "managed"


def test_failure_shows_error_and_keeps_mode(tool, ctx, monkeypatch):
    def boom(iface):
        raise FlintHWUnavailableError("flint-iface-monitor failed: kaboom")

    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", boom)
    _open_monitor(tool, ctx)

    tool.on_key(ctx, "OK")

    assert _wait(lambda: (_render(tool), not tool._monitor_view.busy)[1])
    assert "kaboom" in (tool._monitor_view._error or "")
    assert _modes(tool)["wlan1"] == "managed"


def test_keys_ignored_while_switch_in_flight(tool, ctx, monkeypatch):
    gate = threading.Event()
    calls = []

    def slow(iface):
        calls.append(iface)
        gate.wait(2)
        return iface

    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", slow)
    _open_monitor(tool, ctx)

    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # second press while first is running
    gate.set()
    assert _wait(lambda: (_render(tool), not tool._monitor_view.busy)[1])
    assert calls == ["wlan1"]


def test_detect_slot_refreshes_list(tool, ctx, monkeypatch):
    seen = []
    real = ctx.hal.wifi_interfaces

    def counting():
        seen.append(1)
        return real()

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", counting)
    _open_monitor(tool, ctx)
    before = len(seen)
    tool.on_key(ctx, "KEY2")
    assert _wait(lambda: (_render(tool), len(seen) > before)[1])


def test_empty_list_shows_hint(tool, ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(ctx.hal, "wifi_interfaces", lambda: [])
    monkeypatch.setattr(ctx.hal, "wifi_monitor_mode", lambda iface: calls.append(iface))
    _open_monitor(tool, ctx)

    assert tool._snapshot()["interfaces"] == []
    assert tool.on_key(ctx, "OK") is None  # nothing to toggle, no crash
    assert calls == []
    _render(tool)


def test_listing_error_is_shown(tool, ctx, monkeypatch):
    def boom():
        raise FlintHWUnavailableError("iw dev failed — no wireless subsystem?")

    monkeypatch.setattr(ctx.hal, "wifi_interfaces", boom)
    _open_monitor(tool, ctx)
    assert "iw dev failed" in (tool._snapshot()["error"] or "")
    _render(tool)  # must not raise


def test_back_exits_from_status_and_monitor_pops(tool, ctx):
    tool.init(ctx)
    _wait_probe(tool)

    assert tool.on_key(ctx, "BACK") == "BACK"

    tool.init(ctx)
    _wait_probe(tool)
    tool.on_key(ctx, "KEY3")
    assert tool.current_view == "monitor"
    assert tool.on_key(ctx, "BACK") is None
    assert tool.current_view == "status"


def test_render_before_load_does_not_raise(tool):
    _render(tool)  # init not called yet


def test_deinit_is_idempotent_and_late_results_are_safe(tool, ctx):
    _open_monitor(tool, ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)
    time.sleep(0.05)
    _render(tool)


def test_screen_uses_board_slot_geometry(tool, ctx):
    tool.init(ctx)
    _wait_probe(tool)
    snap = tool._snapshot()
    assert snap["slot_centers"] == ctx.capabilities.action_slot_centers
    assert snap["slot_key_labels"] == ctx.capabilities.action_slot_key_labels
