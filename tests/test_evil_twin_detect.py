import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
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
    from tools.wifi.evil_twin_detect import EvilTwinDetect
    return EvilTwinDetect()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("evil_twin_detect")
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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_scroll_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_render_after_worker_completes(tool, ctx):
    """render() must not raise regardless of whether the worker errored or succeeded."""
    tool.init(ctx)
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise even if _error is set
    tool.deinit(ctx)


def test_evil_twin_detection_logic(tool, ctx):
    """Two beacons with same SSID but different BSSIDs must be flagged as EVIL_TWIN."""
    tool.init(ctx)
    tool.deinit(ctx)

    # Directly feed beacons to the detection logic
    tool._seen_ssids.clear()
    tool._threats.clear()

    b1 = {"ssid": "HomeNet", "bssid": "AA:BB:CC:DD:EE:FF", "channel": 6, "rssi": -50}
    b2 = {"ssid": "HomeNet", "bssid": "11:22:33:44:55:66", "channel": 6, "rssi": -60}
    tool._process_beacon(b1)
    tool._process_beacon(b2)

    evil_twin_threats = [t for t in tool._threats if t["type"] == "EVIL_TWIN"]
    assert len(evil_twin_threats) >= 1
    assert evil_twin_threats[0]["ssid"] == "HomeNet"


def test_pineapple_oui_detection_logic(tool, ctx):
    """Beacon with a known pineapple OUI must be flagged as PINEAPPLE."""
    tool.init(ctx)
    tool.deinit(ctx)

    tool._seen_ssids.clear()
    tool._threats.clear()

    # 00:13:37 is the Hak5 WiFi Pineapple OUI (always-suspicious)
    beacon = {"ssid": "FreeWifi", "bssid": "00:13:37:AA:BB:CC", "channel": 1, "rssi": -70}
    tool._process_beacon(beacon)

    pine_threats = [t for t in tool._threats if t["type"] == "PINEAPPLE"]
    assert len(pine_threats) >= 1
    assert pine_threats[0]["bssid"].upper().startswith("00:13:37")


def test_no_false_positive_for_normal_beacon(tool, ctx):
    """Single beacon with a normal OUI must not produce any threat."""
    tool.init(ctx)
    tool.deinit(ctx)

    tool._seen_ssids.clear()
    tool._threats.clear()

    beacon = {"ssid": "MyRouter", "bssid": "DC:A6:32:AA:BB:CC", "channel": 11, "rssi": -55}
    tool._process_beacon(beacon)

    assert len(tool._threats) == 0


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_detection(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.evil_twin_detect.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._iface
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_captured_threats(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.evil_twin_detect.time.sleep", lambda s: None)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 3

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert isinstance(result["data"]["threats"], list)
    tool.deinit(ctx)


def test_channel_hop_failure_stops_and_reports_scan(tool, ctx, monkeypatch):
    error = RuntimeError("nexutil channel timed out")
    tool._ctx = ctx
    tool._iface = "wlan0"
    tool._running = True
    tool._stop_event.clear()
    monkeypatch.setattr("tools.wifi.evil_twin_detect.enter_monitor_mode", lambda *_args: "wlan0")
    monkeypatch.setattr("tools.wifi.evil_twin_detect.exit_monitor_mode", lambda *_args: None)
    from flint.core.prefs import Prefs, PrefsStore
    monkeypatch.setattr(PrefsStore, "load", lambda: Prefs(monitor_source="onboard"))

    def fail_sweep(_ctx, _interface, _on_beacon, _stop_flag, on_error):
        on_error(error)

    monkeypatch.setattr("tools.wifi.evil_twin_detect.run_onboard_channel_sweep", fail_sweep)

    tool._worker()

    assert tool._error == "Channel hop: nexutil channel timed out"
    assert tool._stop_event.is_set()
    assert tool._running is False
