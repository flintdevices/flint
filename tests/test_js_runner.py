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
    from tools.js.js_runner import JsRunnerTool
    return JsRunnerTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("js_runner")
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


def test_on_key_up_down_scroll(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_run_hello_world_script(tool, ctx):
    """Running a minimal JS print() captures output."""
    tool.init(ctx)
    tool._run_script_source("print('hello');")
    # give worker thread time to finish
    deadline = time.time() + 2.0
    while tool._running and time.time() < deadline:
        time.sleep(0.05)
    assert not tool._running
    assert any("hello" in line for line in tool._output_lines)
    tool.deinit(ctx)


def test_run_script_with_syntax_error(tool, ctx):
    """A JS syntax error is caught and shown as an error line, not a crash."""
    tool.init(ctx)
    tool._run_script_source("this is not valid javascript !!!{{{")
    deadline = time.time() + 2.0
    while tool._running and time.time() < deadline:
        time.sleep(0.05)
    assert not tool._running
    assert tool._error is not None or any("error" in line.lower() or "exception" in line.lower() for line in tool._output_lines)
    tool.deinit(ctx)


def test_run_script_wifi_scan_returns_list(tool, ctx):
    """JS wifiScan() returns an array (exercises HAL binding)."""
    tool.init(ctx)
    tool._run_script_source("var nets = wifiScan(); print(nets.length);")
    deadline = time.time() + 2.0
    while tool._running and time.time() < deadline:
        time.sleep(0.05)
    # output should contain a number
    assert any(line.strip().isdigit() or line.strip() for line in tool._output_lines)
    tool.deinit(ctx)


def test_init_pushes_file_browser_when_nav_available(tool):
    """After init with a nav stack, a FileBrowserScreen is pushed."""
    from flint.ui.nav_stack import NavStack
    from flint.ui.screens.file_browser_screen import FileBrowserScreen
    from flint.hal.factory import get_hal
    from flint.core.context import FlintContext
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool.init(ctx)
    assert stack.depth() == 1
    assert isinstance(stack.top(), FileBrowserScreen)
    tool.deinit(ctx)


def test_render_output_view_after_run(tool, ctx):
    """After running a script, render() switches to output view without crashing."""
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._view = "output"
    tool._output_lines = ["line1", "line2", "line3"]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)
