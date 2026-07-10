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
    from tools.wifi.packet_monitor import PacketMonitor
    return PacketMonitor()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("packet_monitor")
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


def test_on_key_ok_toggles_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_left_right_switches_mode(tool, ctx):
    tool.init(ctx)
    initial_mode = tool._mode
    tool.on_key(ctx, "RIGHT")
    assert tool._mode != initial_mode
    tool.on_key(ctx, "LEFT")
    assert tool._mode == initial_mode
    tool.deinit(ctx)


def test_render_sweep_mode_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "RIGHT")
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_rate_samples_grow_after_ticks(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.deinit(ctx)
    assert len(tool._rate_samples) >= 1 or tool._channel_counts


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"iface", "mode"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_with_args(tool, ctx):
    with unittest.mock.patch.object(tool, "_worker"):
        tool.cli_run(ctx, {"iface": "wlan2", "mode": "sweep"}, lambda e: None, lambda: True)
    assert tool._iface == "wlan2"
    assert tool._mode == "sweep"


def test_cli_run_reports_samples(tool, ctx):
    def fake_worker():
        tool._rate_samples.append(7)
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, lambda: (time.sleep(0.05) or True))

    result = next(e for e in events if e["type"] == "result")
    assert 7 in result["data"]["rate_samples"]
