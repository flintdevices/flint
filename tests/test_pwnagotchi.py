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
    from tools.wifi.pwnagotchi import PwnagotchiDetector
    return PwnagotchiDetector()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("pwnagotchi")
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


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_do_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_peers_populated_from_mock(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.deinit(ctx)
    assert len(tool._peers) > 0


def test_peer_deduplication(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.deinit(ctx)
    bssids = [p["bssid"] for p in tool._peers.values()]
    assert len(bssids) == len(set(bssids)), "Duplicate peers detected"


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"iface"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_with_args(tool, ctx):
    with unittest.mock.patch.object(tool, "_worker"):
        tool.cli_run(ctx, {"iface": "wlan3"}, lambda e: None, lambda: True)
    assert tool._iface == "wlan3"


def test_cli_run_reports_peers(tool, ctx):
    def fake_worker():
        tool._peers["aa:bb"] = {"bssid": "aa:bb", "name": "unit", "pwnd_tot": 3, "rssi": -40}
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, lambda: (time.sleep(0.05) or True))

    result = next(e for e in events if e["type"] == "result")
    assert any(p["bssid"] == "aa:bb" for p in result["data"]["peers"])
