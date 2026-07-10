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
    from tools.wifi.station_scan import StationScanTool
    return StationScanTool()


class _ImmediateThread:
    """Runs the target synchronously so worker side effects are observable."""

    def __init__(self, target=None, args=(), daemon=None):
        self._target = target
        self._args = args

    def start(self) -> None:
        if self._target is not None:
            self._target(*self._args)

    def is_alive(self) -> bool:
        return False

    def join(self, timeout=None) -> None:
        pass


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("station_scan")
    assert tool is not None
    assert tool.name
    assert tool.category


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


def test_render_list_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_detail_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool._nav_push("detail")
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_ok_toggles_detail(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    # Inject a fake client so OK can select one
    tool._clients = [{"mac": "AA:BB:CC:DD:EE:01", "bssid": "AA:BB:CC:DD:EE:99",
                      "power": -55, "packets": 10, "probes": [], "vendor": "Apple",
                      "essid": "TestNet"}]
    tool._selected = 0
    tool.on_key(ctx, "OK")
    assert tool.current_view == "detail"
    tool.on_key(ctx, "OK")
    assert tool.current_view == "list"
    tool.deinit(ctx)


def test_on_key_key1_cycles_sort(tool, ctx):
    tool.init(ctx)
    initial = tool._sort_mode
    tool.on_key(ctx, "KEY1")
    assert tool._sort_mode != initial
    tool.on_key(ctx, "KEY1")
    assert tool._sort_mode == initial
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_and_reports_clients(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.station_scan.threading.Thread", _ImmediateThread)
    monkeypatch.setattr("tools.wifi.station_scan.time.sleep", lambda s: None)

    def fake_worker(iface: str) -> None:
        tool._clients = [{"mac": "AA:BB:CC:DD:EE:01", "bssid": "AA:BB:CC:DD:EE:99",
                           "power": -55, "packets": 10, "probes": [], "vendor": "Apple",
                           "essid": "TestNet"}]

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1

    events = []
    with unittest.mock.patch.object(tool, "_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("clients seen: 1" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["clients"][0]["mac"] == "AA:BB:CC:DD:EE:01"
