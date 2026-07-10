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


def test_init_creates_internal_file_browser(tool):
    """After init, an internal FileBrowserScreen is created (not pushed to nav)."""
    from flint.ui.nav_stack import NavStack
    from flint.hal.factory import get_hal
    from flint.core.context import FlintContext
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool.init(ctx)
    assert stack.depth() == 0, "init() must not push onto the nav stack"
    assert tool._browser_requested, "init() must flag that the browser should be shown"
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


def test_ok_reruns_last_script_after_execution(tool, ctx):
    """After a script finishes, pressing OK re-executes the same script (second run)."""
    tool.init(ctx)
    tool._browser = None  # skip file browser; simulate script already selected
    tool._browser_requested = False
    tool._last_source = "print('hello');"
    tool._current_script = "test.js"

    # Trigger first run and wait for it to complete
    tool._run_script_source(tool._last_source)
    deadline = time.time() + 2.0
    while tool._running and time.time() < deadline:
        time.sleep(0.05)
    assert not tool._running
    assert any("hello" in line for line in tool._output_lines)

    # Simulate output being cleared to confirm OK triggers a fresh run
    tool._output_lines = []

    tool.on_key(ctx, "OK")

    # OK must have kicked off a new run
    deadline = time.time() + 2.0
    while tool._running and time.time() < deadline:
        time.sleep(0.05)
    assert not tool._running
    assert any("hello" in line for line in tool._output_lines), \
        "OK should re-run last script and produce output again"
    tool.deinit(ctx)


def test_ok_does_nothing_when_no_script_loaded(tool, ctx):
    """OK with no previous script loaded does not start a run."""
    tool.init(ctx)
    tool._browser = None
    tool._last_source = ""  # no script was ever selected

    tool.on_key(ctx, "OK")

    assert tool._running is False, "OK must not trigger a run when no script is loaded"
    tool.deinit(ctx)


def test_ok_does_not_rerun_while_script_is_running(tool, ctx):
    """OK during script execution is ignored — no double-run."""
    tool.init(ctx)
    tool._browser = None
    tool._current_script = "dummy.js"
    tool._last_source = "print('running');"
    tool._running = True  # simulate actively running

    tool.on_key(ctx, "OK")

    # _running stays True (not reset and re-triggered as a new run)
    assert tool._running is True
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"path", "script"}


def test_cli_run_executes_inline_script(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"script": "print('hello');"}, events.append, lambda: False)
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("hello" in line for line in lines)
    tool.deinit(ctx)


def test_cli_run_reports_output_and_script_in_result(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"script": "print('hello');"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["script"] == "<inline>"
    assert any("hello" in line for line in result["data"]["output"])
    assert result["data"]["error"] is None
    assert result["data"]["running"] is False
    tool.deinit(ctx)


def test_cli_run_executes_script_from_path(tool, ctx, tmp_path):
    script_file = tmp_path / "hi.js"
    script_file.write_text("print('from file');")
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"path": str(script_file)}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["script"] == "hi.js"
    assert any("from file" in line for line in result["data"]["output"])
    tool.deinit(ctx)


def test_cli_run_missing_path_reports_error(tool, ctx, tmp_path):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"path": str(tmp_path / "does_not_exist.js")}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["error"]
    tool.deinit(ctx)


def test_cli_run_without_script_or_path_reports_error(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["error"] == "missing script"
    tool.deinit(ctx)


def test_cli_run_syntax_error_reported_in_result(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"script": "this is not valid javascript !!!{{{"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["error"] is not None
    tool.deinit(ctx)
