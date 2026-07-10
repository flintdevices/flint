import os
import time

os.environ["FLINT_MOCK_HAL"] = "1"

import unittest.mock

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.eapol_inject import EapolInjectTool
    return EapolInjectTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("eapol_inject")
    assert t is not None
    assert t.name
    assert t.category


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


def test_on_key_tab_toggles_mode(tool, ctx):
    tool.init(ctx)
    initial_mode = tool._mode
    tool.on_key(ctx, "TAB")
    assert tool._mode != initial_mode
    tool.deinit(ctx)


def test_on_key_key1_toggles_mode(tool, ctx):
    tool.init(ctx)
    initial_mode = tool._mode
    tool.on_key(ctx, "KEY1")
    assert tool._mode != initial_mode
    tool.deinit(ctx)


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "UP")
    tool.deinit(ctx)


def test_render_active_mode_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._mode = "active"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_after_mock_frames_captured(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    time.sleep(0.15)  # let worker accumulate mock frames
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)
    assert tool._total_frames >= 0  # did not crash


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"iface", "mode"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_sniff_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_with_args(tool, ctx):
    with unittest.mock.patch.object(tool, "_sniff_worker"):
        tool.cli_run(ctx, {"iface": "wlan4mon", "mode": "active"}, lambda e: None, lambda: True)
    assert tool._iface == "wlan4mon"
    assert tool._mode == "active"


def test_cli_run_reports_frame_counts(tool, ctx):
    def fake_worker():
        tool._total_frames = 4
        tool._complete_hs = 1
        tool._aps["aa:bb:cc:dd:ee:ff"] = {
            "msg1": True, "msg2": True, "msg3": True, "msg4": True,
            "client": "11:22:33:44:55:66", "ch": 6,
        }
        tool._running = False

    events = []
    with unittest.mock.patch.object(tool, "_sniff_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, lambda: (time.sleep(0.05) or True))

    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["total_frames"] == 4
    assert result["data"]["complete_handshakes"] == 1
    assert "aa:bb:cc:dd:ee:ff" in result["data"]["aps"]
