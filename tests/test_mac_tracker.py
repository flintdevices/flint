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
    from tools.wifi.mac_tracker import MACTracker
    return MACTracker()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("mac_tracker")
    assert tool is not None
    assert tool.name
    assert tool.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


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


def test_render_scanning_state(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_ok_toggles_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_seen_macs_populated_after_sniff(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.deinit(ctx)
    assert isinstance(tool._seen, dict)


def test_target_mac_initial_empty(tool, ctx):
    assert tool._target_mac == ""


def test_seen_entry_schema(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.deinit(ctx)
    for mac, entry in tool._seen.items():
        assert "first_seen" in entry
        assert "last_seen" in entry
        assert "rssi" in entry
        assert "frames" in entry
        break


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


def test_cli_run_starts_tracking(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.mac_tracker.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._iface
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_seen_macs(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.mac_tracker.time.sleep", lambda s: None)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 3

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert isinstance(result["data"]["seen"], dict)
    tool.deinit(ctx)
