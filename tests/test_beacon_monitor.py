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
    from tools.wifi.beacon_monitor import BeaconMonitor
    return BeaconMonitor()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("beacon_monitor")
    assert t is not None
    assert t.name
    assert t.category == "WiFi"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_shows_beacons_after_scan(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    # At least one non-black pixel in content area (beacon rows rendered)
    pixels = [img.getpixel((x, 50)) for x in range(4, 316, 10)]
    assert any(sum(p) > 30 for p in pixels), "Expected visible content in beacon table"


def test_on_key_ok_starts_and_stops(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # must not raise regardless of state
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_render_does_not_use_hardcoded_rgb(tool, ctx):
    """Smoke: render completes without TypeError from bad color args."""
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_start_scan") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_start.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_scan_and_stops_on_should_stop(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.beacon_monitor.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._iface
    assert not tool._running
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_beacons(tool, ctx, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr("tools.wifi.beacon_monitor.time.sleep", lambda s: real_sleep(0.01))

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 5

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("beacon:" in line for line in lines)

    results = [e["data"] for e in events if e["type"] == "result"]
    assert results
    assert results[0]["beacons"]
    tool.deinit(ctx)


def test_channel_hop_failure_stops_and_reports_scan(tool, ctx, monkeypatch):
    error = RuntimeError("nexutil channel timed out")
    tool._ctx = ctx
    tool._iface = "wlan0"
    tool._running = True
    tool._stop_event.clear()
    monkeypatch.setattr("tools.wifi.beacon_monitor.enter_monitor_mode", lambda *_args: "wlan0")

    from flint.core.prefs import Prefs, PrefsStore
    monkeypatch.setattr(PrefsStore, "load", lambda: Prefs(monitor_source="onboard"))

    def fail_sweep(_ctx, _interface, _on_beacon, _stop_flag, on_error):
        on_error(error)

    monkeypatch.setattr("tools.wifi.beacon_monitor.run_onboard_channel_sweep", fail_sweep)

    tool._worker()

    assert tool._error == "Channel hop: nexutil channel timed out"
    assert tool._stop_event.is_set()
    assert tool._running is False


def test_ok_does_not_start_second_worker_while_stopped_capture_finishes(tool, ctx, monkeypatch):
    class _FinishingWorker:
        @staticmethod
        def is_alive():
            return True

    starts = []
    tool._running = False
    tool._gate._available = True
    tool._worker_thread = _FinishingWorker()
    monkeypatch.setattr(tool, "_start_scan", lambda: starts.append(True))

    tool.on_key(ctx, "OK")

    assert starts == []
