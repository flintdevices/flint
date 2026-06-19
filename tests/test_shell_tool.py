import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time
import pytest
from pathlib import Path
from typing import Callable
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from PIL import Image


ECHO_YAML = Path(__file__).parent / "fixtures" / "echo_tool.yaml"
IFACE_YAML = Path(__file__).parent / "fixtures" / "iface_tool.yaml"


@flint_tool
class EchoTool(ShellTool):
    id = "echo_test"
    tool_yaml = str(ECHO_YAML)


@flint_tool
class IfaceTool(ShellTool):
    id = "iface_test"
    tool_yaml = str(IFACE_YAML)


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return EchoTool()


def test_name_and_category_loaded_from_yaml(tool, ctx):
    tool.init(ctx)
    assert tool.name == "Echo"
    assert tool.category == "Test"
    tool.deinit(ctx)


def test_render_returns_without_error(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    from flint.display.config import ScaledDraw
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_before_run_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_run_starts_subprocess_and_produces_output(tool, ctx):
    tool.init(ctx)
    # echo_tool.yaml has 1 param: message; navigate to Run button
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")   # trigger RUN
    time.sleep(0.3)
    assert len(tool._output_screens[0].lines) > 0
    tool.deinit(ctx)


def test_deinit_while_running_does_not_hang(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)  # must return within 2s


def test_iface_param_choices_populated_from_hal(ctx):
    tool = IfaceTool()
    tool.init(ctx)
    param = next(p for p in tool._param_screen._params if p.key == "interface")
    assert param.type == "iface"
    assert len(param.choices) > 0
    assert "lo" not in param.choices
    tool.deinit(ctx)


def test_iface_param_default_set_to_first_interface(ctx):
    tool = IfaceTool()
    tool.init(ctx)
    param = next(p for p in tool._param_screen._params if p.key == "interface")
    assert tool._param_screen.values["interface"] == param.choices[0]
    tool.deinit(ctx)


def test_deinit_before_spawn_starts_leaves_stop_flag_set(ctx, monkeypatch):
    """deinit() called before the worker thread reaches sys_spawn must not
    reset _killed — the stop_flag must still be True when spawn is invoked,
    so the process never runs unsupervised."""
    stop_flag_at_spawn: list[bool] = []

    # Barrier: hold worker thread just before it calls spawn
    spawn_gate = threading.Event()
    spawn_reached = threading.Event()

    def gated_spawn(
        argv: list[str],
        on_line: Callable[[str], None],
        stop_flag: Callable[[], bool],
    ) -> int:
        spawn_reached.set()    # signal that thread is about to call spawn
        spawn_gate.wait()      # wait for deinit to complete
        stop_flag_at_spawn.append(stop_flag())
        return 0

    monkeypatch.setattr(ctx.hal, "sys_spawn", gated_spawn)

    tool = EchoTool()
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")   # starts worker thread

    # Wait until thread is blocked at spawn_gate
    spawn_reached.wait(timeout=2.0)
    # Now call deinit — worker is alive, join will time out (gate is closed)
    tool.deinit(ctx)
    # Unblock the worker so it can record stop_flag and exit
    spawn_gate.set()

    # Give the thread a moment to record and exit
    time.sleep(0.1)

    assert stop_flag_at_spawn, "spawn was never called (test setup error)"
    assert stop_flag_at_spawn[0] is True, (
        "stop_flag was False when spawn started — deinit reset _killed, "
        "allowing the process to run after tool exit"
    )


def test_shell_tool_propagates_push_tuple_from_param_screen(ctx):
    """PUSH tuple from ParamScreen must bubble up through ShellTool.on_key."""
    tool = EchoTool()
    tool.init(ctx)
    # Patch param_screen to return a PUSH tuple
    fake_screen = object()
    tool._param_screen.on_key = lambda key: ("PUSH", fake_screen)
    result = tool.on_key(ctx, "OK")
    assert isinstance(result, tuple)
    assert result[0] == "PUSH"
    assert result[1] is fake_screen
