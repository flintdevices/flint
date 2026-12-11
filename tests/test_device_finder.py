import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.wifi.device_finder import rssi_to_beep


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.device_finder import DeviceFinder
    return DeviceFinder()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("device_finder")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_networks_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_back_from_root_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_on_key_ok_pushes_clients_view(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "OK")
    assert tool.current_view == "clients"
    tool.deinit(ctx)


def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_no_monitor_dongle(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._running is False
    assert any("monitor mode not available" in e.get("text", "") for e in events)
    assert events[-1] == {"type": "result", "data": {"error": "monitor mode not available"}}


def _inject_one_network_with_client(tool) -> None:
    tool._aps = {
        "AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45},
    }
    tool._clients = [
        {"mac": "11:22:33:44:55:66", "bssid": "AA:BB:CC:DD:EE:01", "power": -55,
         "packets": 10, "probes": [], "vendor": "Apple", "essid": "FlintLab"},
    ]


def test_render_clients_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_clients_view_empty_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_from_clients_returns_to_networks(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    result = tool.on_key(ctx, "BACK")
    assert result is None
    assert tool.current_view == "networks"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# rssi_to_beep (pure function)
# ---------------------------------------------------------------------------

def test_rssi_to_beep_no_reading_is_slowest_lowest():
    interval, freq = rssi_to_beep(None)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_floor_is_slowest_lowest():
    interval, freq = rssi_to_beep(-90)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_below_floor_clamped():
    interval, freq = rssi_to_beep(-110)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_ceiling_is_fastest_highest():
    interval, freq = rssi_to_beep(-35)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_above_ceiling_clamped():
    interval, freq = rssi_to_beep(-10)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_midpoint():
    interval, freq = rssi_to_beep(-62.5)  # halfway between -90 and -35
    assert abs(interval - 0.76) < 0.01
    assert 1200 <= freq <= 1300


# ---------------------------------------------------------------------------
# Hunt view
# ---------------------------------------------------------------------------

def test_start_hunt_on_ap_sets_target_and_pushes_hunt_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "KEY2")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "ap", "mac": "AA:BB:CC:DD:EE:01", "label": "FlintLab"}
    tool.deinit(ctx)


def test_start_hunt_on_client_from_clients_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "client", "mac": "11:22:33:44:55:66", "label": "11:22:33:44:55:66"}
    tool.deinit(ctx)


def test_hunt_loop_reads_live_rssi_from_aps(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    assert tool._last_rssi == -40
    tool.deinit(ctx)


def test_hunt_loop_no_reading_when_target_missing(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:99", "Ghost")
    time.sleep(0.05)
    assert tool._last_rssi is None
    tool.deinit(ctx)


def test_render_hunt_meter_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_hunt_chart_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    tool.on_key(ctx, "KEY1")  # toggle to chart view
    assert tool._hunt_view == "chart"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_from_hunt_stops_beeper_and_returns(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "clients"
    assert tool._hunt_active is False
    tool.deinit(ctx)
