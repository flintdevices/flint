import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import unittest.mock
import pytest
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.multissid_tracker import MultiSSIDTracker
    return MultiSSIDTracker()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("multissid_tracker")
    assert tool is not None
    assert tool.name
    assert tool.category == "WiFi"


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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_key1_toggles_capture(tool, ctx):
    tool.init(ctx)
    assert not tool._running
    tool.on_key(ctx, "KEY1")
    assert tool._running
    tool.on_key(ctx, "KEY1")
    assert not tool._running
    tool.deinit(ctx)


def test_on_key_tab_no_longer_toggles_capture(tool, ctx):
    """ADR-0022: TAB only switches view/mode; start/stop is OK or slot 1."""
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    assert not tool._running
    tool.deinit(ctx)


def test_probe_callback_tracks_ssids(tool, ctx):
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "HomeNet", -60)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "WorkNet", -55)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "CafeWifi", -70)
    with tool._lock:
        ssids = tool._probes.get("AA:BB:CC:DD:EE:FF", set())
    assert len(ssids) == 3
    assert "HomeNet" in ssids
    tool.deinit(ctx)


def test_probe_deduplicates_same_ssid(tool, ctx):
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "HomeNet", -60)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "HomeNet", -65)
    with tool._lock:
        ssids = tool._probes.get("AA:BB:CC:DD:EE:FF", set())
    assert len(ssids) == 1
    tool.deinit(ctx)


def test_alert_threshold_marks_confirmed(tool, ctx):
    tool.init(ctx)
    mac = "11:22:33:44:55:66"
    for i in range(3):
        tool._on_probe(mac, f"SSID_{i}", -60)
    with tool._lock:
        confirmed = tool._confirmed
    assert mac in confirmed
    tool.deinit(ctx)


def test_below_threshold_not_confirmed(tool, ctx):
    tool.init(ctx)
    mac = "AA:BB:CC:DD:EE:FF"
    tool._on_probe(mac, "SSID_0", -60)
    tool._on_probe(mac, "SSID_1", -55)
    with tool._lock:
        confirmed = tool._confirmed
    assert mac not in confirmed
    tool.deinit(ctx)


def test_render_devices_view_shows_list(tool, ctx):
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net1", -60)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    # Should not raise; list screen populated
    assert tool._list_screen is not None
    tool.deinit(ctx)


def test_render_detail_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net1", -60)
    tool._nav_push("detail")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_switches_to_detail(tool, ctx):
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net1", -60)
    tool.on_key(ctx, "OK")
    assert tool.current_view == "detail"
    tool.deinit(ctx)


def test_on_key_left_returns_to_devices(tool, ctx):
    tool.init(ctx)
    tool._nav_push("detail")
    tool.on_key(ctx, "LEFT")
    assert tool.current_view == "devices"
    tool.deinit(ctx)


def test_export_creates_file(tool, ctx, tmp_path, monkeypatch):
    import tools.wifi.multissid_tracker as mod
    monkeypatch.setattr(mod, "_LOOT_DIR", str(tmp_path))
    tool.init(ctx)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net1", -60)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net2", -55)
    tool._on_probe("AA:BB:CC:DD:EE:FF", "Net3", -50)
    fname = tool._export_loot()
    assert (tmp_path / fname).exists()
    tool.deinit(ctx)


def test_export_json_schema(tool, ctx, tmp_path, monkeypatch):
    import json
    import tools.wifi.multissid_tracker as mod
    monkeypatch.setattr(mod, "_LOOT_DIR", str(tmp_path))
    tool.init(ctx)
    mac = "AA:BB:CC:DD:EE:FF"
    for ssid in ("Net1", "Net2", "Net3"):
        tool._on_probe(mac, ssid, -60)
    fname = tool._export_loot()
    data = json.loads((tmp_path / fname).read_text())
    assert "devices" in data
    assert len(data["devices"]) >= 1
    device = data["devices"][0]
    assert "mac" in device
    assert "ssids" in device
    assert "ssid_count" in device
    assert "confirmed" in device
    tool.deinit(ctx)


def test_render_devices_with_probes_uses_list_screen(tool, ctx):
    """After probes arrive, render uses ListMenuScreen without error."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._probes = {
        "AA:BB:CC:DD:EE:01": {"HomeNetwork", "CoffeeShop"},
        "AA:BB:CC:DD:EE:02": {"WorkWifi"},
    }
    tool._rebuild_list()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_device_select_pushes_detail_view(tool, ctx):
    """Selecting a device in the list screen pushes the detail view."""
    tool.init(ctx)
    tool._probes = {"AA:BB:CC:DD:EE:01": {"Net1", "Net2"}}
    tool._rebuild_list()
    tool.on_key(ctx, "OK")
    assert tool.current_view == "detail"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_toggle_capture") as mock_toggle:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_toggle.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_capture_and_stops_on_should_stop(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.multissid_tracker.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._iface
    assert not tool._running
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_confirmed_devices(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.multissid_tracker.time.sleep", lambda s: None)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        if call_count["n"] > 1:
            return True
        mac = "AA:BB:CC:DD:EE:FF"
        for i in range(3):
            tool._on_probe(mac, f"SSID_{i}", -60)
        return False

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("confirmed multi-ssid client" in line for line in lines)

    results = [e["data"] for e in events if e["type"] == "result"]
    assert results
    devices = results[0]["devices"]
    assert any(d["confirmed"] for d in devices)
    tool.deinit(ctx)
