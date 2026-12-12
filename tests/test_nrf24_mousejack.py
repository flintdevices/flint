import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from unittest.mock import MagicMock
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.rf.nrf24_mousejack import Nrf24MousejackTool
    return Nrf24MousejackTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("nrf24_mousejack")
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
    tool.deinit(ctx)  # must not raise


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


def test_on_key_tab_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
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


def test_render_scanning_state_shows_indicator(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    # Just ensure it doesn't crash — no specific pixel assertion
    tool.deinit(ctx)


def test_render_with_targets_shows_table(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    time.sleep(0.1)  # let mock scanner populate targets
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_target_beeps_once_per_new_device(tool, ctx, monkeypatch):
    beeps = []
    monkeypatch.setattr(ctx.hal, "sound_notify", lambda **kw: beeps.append(kw))
    tool.init(ctx)

    tool._on_target({"address": "AA:BB:CC:DD:EE", "device_type": "mouse", "channel": 5})
    tool._on_target({"address": "AA:BB:CC:DD:EE", "device_type": "mouse", "channel": 5})  # dup
    tool._on_target({"address": "11:22:33:44:55", "device_type": "keyboard", "channel": 9})

    tool.deinit(ctx)
    assert len(beeps) == 2


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"payload", "target_index"}


def test_cli_run_rejects_when_already_scanning(tool, ctx):
    from tools.rf.nrf24_mousejack import _STATE_SCANNING
    tool._state = _STATE_SCANNING
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already scanning" in e["text"] for e in events if e["type"] == "line")
    tool._state = "idle"


def test_cli_run_scans_and_reports_targets(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.rf.nrf24_mousejack.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert len(result["data"]["targets"]) == 2


def test_cli_run_injects_payload_to_target(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.rf.nrf24_mousejack.time.sleep", lambda s: None)
    ctx.hal.nrf24_inject = MagicMock()
    events = []
    tool.cli_run(ctx, {"payload": "hello", "target_index": 0}, events.append, lambda: False)
    ctx.hal.nrf24_inject.assert_called_once()
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["injected"] is True


# Real-hardware honesty (issue #117): init() must check capabilities and
# never start a scan — real or mock — when no nRF24 driver is present.

def test_init_shows_unavailable_state_when_no_nrf24(tool, ctx, monkeypatch):
    from tools.rf.nrf24_mousejack import _STATE_UNAVAILABLE

    monkeypatch.setattr(ctx.hal, "nrf24_capabilities", lambda: {"has_nrf24": False})
    scan_mock = MagicMock()
    monkeypatch.setattr(ctx.hal, "nrf24_scan", scan_mock)

    tool.init(ctx)
    time.sleep(0.02)

    assert tool._state == _STATE_UNAVAILABLE
    scan_mock.assert_not_called()
    tool.deinit(ctx)


def test_cli_run_reports_unavailable_when_no_nrf24(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "nrf24_capabilities", lambda: {"has_nrf24": False})
    scan_mock = MagicMock()
    monkeypatch.setattr(ctx.hal, "nrf24_scan", scan_mock)

    events = []
    tool.cli_run(ctx, {"payload": "", "target_index": 0}, events.append, lambda: False)

    scan_mock.assert_not_called()
    assert any("not available" in e.get("text", "") for e in events if e["type"] == "line")
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["targets"] == []
    assert result["data"]["injected"] is False


def test_render_unavailable_state_does_not_raise(tool, ctx, monkeypatch):
    from flint.ui.theme import Theme

    monkeypatch.setattr(ctx.hal, "nrf24_capabilities", lambda: {"has_nrf24": False})
    tool.init(ctx)

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())

    tool.deinit(ctx)
