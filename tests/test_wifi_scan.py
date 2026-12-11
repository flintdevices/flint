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
    from tools.wifi.wifi_scan import WifiScan
    return WifiScan()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("wifi_scan")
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


def test_render_scanning_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_results_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_on_key_ok_rescans(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    tool.on_key(ctx, "OK")
    assert tool._scanning
    tool.deinit(ctx)


def test_scan_populates_aps_from_mock(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    assert len(tool._aps) > 0
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._scanning = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_scan(tool, ctx, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr("tools.wifi.wifi_scan.time.sleep", lambda s: real_sleep(0.01))

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 5

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_scanned_aps(tool, ctx, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr("tools.wifi.wifi_scan.time.sleep", lambda s: real_sleep(0.01))

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 20

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert len(result["data"]["aps"]) > 0
    tool.deinit(ctx)


def test_ssid_label_blank_shows_hidden():
    from tools.wifi.wifi_scan import _ssid_label
    assert _ssid_label("") == "<hidden>"
    assert _ssid_label(None) == "<hidden>"
    assert _ssid_label("FlintLab") == "FlintLab"
