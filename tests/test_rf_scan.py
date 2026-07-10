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
    from tools.rf.rf_scan import RfScanTool
    return RfScanTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_scan")
    assert tool is not None
    assert tool.name
    assert tool.category == "RF"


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


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_tab_starts_scan(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    time.sleep(0.05)
    tool.deinit(ctx)


def test_on_key_key1_starts_scan(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    time.sleep(0.05)
    tool.deinit(ctx)


def test_on_key_ok_replay_does_not_raise_when_no_signal(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_render_after_signal_captured_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    # Inject a mock captured signal directly
    tool._signal = {
        "freq_hz": 433920000,
        "protocol": "RcSwitch",
        "preset": "1",
        "key": 0xA1B2C3,
        "bit_len": 24,
        "te": 350,
        "data": "350 -1050 350 -1050",
        "manufacturer": "Unknown",
    }
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_error_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._error = "No RF hardware"
    tool._scanning = False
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
    tool.init(ctx)
    tool._scanning = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool._scanning = False
    tool.deinit(ctx)


def test_cli_run_reports_signal_in_result(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["signal"] is not None
    assert result["data"]["signal"]["freq_hz"] == 433920000
    tool.deinit(ctx)
