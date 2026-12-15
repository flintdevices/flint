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
    tool.on_key(ctx, "KEY1")   # key 4 = Run (ADR-0022)
    time.sleep(0.3)
    assert len(tool._output_screens[0].lines) > 0
    tool.deinit(ctx)


def test_deinit_while_running_does_not_hang(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")   # key 4 = Run (ADR-0022)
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
    tool.on_key(ctx, "KEY1")   # key 4 = Run (ADR-0022)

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


# ---------------------------------------------------------------------------
# _build_argv hook
# ---------------------------------------------------------------------------

@flint_tool
class CustomArgvTool(ShellTool):
    id = "custom_argv_test"
    tool_yaml = str(ECHO_YAML)

    def _build_argv(self) -> list[str]:
        return ["echo", "custom_arg"]


def test_build_argv_override_is_used_instead_of_param_screen(ctx):
    """When a subclass overrides _build_argv, that argv must reach the runner."""
    captured: list[list[str]] = []

    class FakeRunner:
        def run(self, argv, on_line, stop_flag):
            captured.append(argv)
            return 0

    ctx2 = FlintContext(hal=get_hal())
    ctx2.process_runner = FakeRunner()  # type: ignore[attr-defined]

    tool = CustomArgvTool()
    tool.init(ctx2)
    tool.on_key(ctx2, "KEY1")   # key 4 = Run (ADR-0022)
    time.sleep(0.3)
    assert len(captured) == 1
    assert captured[0] == ["echo", "custom_arg"]
    tool.deinit(ctx2)


def test_build_argv_default_falls_back_to_param_screen(ctx):
    """Default _build_argv (not overridden) must use ParamScreen.build_argv()."""
    captured: list[list[str]] = []

    class FakeRunner:
        def run(self, argv, on_line, stop_flag):
            captured.append(argv)
            return 0

    ctx2 = FlintContext(hal=get_hal())
    ctx2.process_runner = FakeRunner()  # type: ignore[attr-defined]

    tool = EchoTool()
    tool.init(ctx2)
    tool.on_key(ctx2, "KEY1")   # key 4 = Run (ADR-0022)
    time.sleep(0.3)
    assert len(captured) == 1
    assert captured[0][0] == "echo"
    tool.deinit(ctx2)


# ---------------------------------------------------------------------------
# process_runner injection through _build_argv
# ---------------------------------------------------------------------------

def test_process_runner_used_when_build_argv_overridden(ctx):
    """process_runner must be honoured even when _build_argv is overridden."""
    runner_called = threading.Event()

    class FakeRunner:
        def run(self, argv, on_line, stop_flag):
            runner_called.set()
            return 0

    ctx2 = FlintContext(hal=get_hal())
    ctx2.process_runner = FakeRunner()  # type: ignore[attr-defined]

    tool = CustomArgvTool()
    tool.init(ctx2)
    tool.on_key(ctx2, "KEY1")   # key 4 = Run (ADR-0022)
    assert runner_called.wait(timeout=2.0), "process_runner.run was never called"
    tool.deinit(ctx2)


# ---------------------------------------------------------------------------
# _build_output_screens hook
# ---------------------------------------------------------------------------

class _FakeScreen:
    def __init__(self):
        self.lines: list[str] = []
        self.finished: list[int] = []

    def push_line(self, line: str) -> None:
        self.lines.append(line)

    def finish(self, rc: int) -> None:
        self.finished.append(rc)

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None

    def render(self, draw, img, theme=None) -> None:
        pass


@flint_tool
class RichArgvTool(ShellTool):
    id = "rich_argv_test"
    tool_yaml = str(ECHO_YAML)
    _fake_screen: "_FakeScreen | None" = None

    def _build_argv(self) -> list[str]:
        return ["echo", "rich_output"]

    def _build_output_screens(self) -> list:
        self.__class__._fake_screen = _FakeScreen()
        return [self.__class__._fake_screen]


def test_build_output_screens_hook_replaces_default_output_screen(ctx):
    """When _build_output_screens is overridden it must be used instead of the default OutputScreen."""
    ctx2 = FlintContext(hal=get_hal())

    tool = RichArgvTool()
    tool.init(ctx2)
    tool.on_key(ctx2, "KEY1")   # key 4 = Run (ADR-0022)
    time.sleep(0.3)
    assert len(tool._output_screens) == 1
    assert isinstance(tool._output_screens[0], _FakeScreen)
    tool.deinit(ctx2)


def test_build_output_screens_receives_output_lines(ctx):
    """Lines produced by the subprocess must reach the screens from _build_output_screens."""
    ctx2 = FlintContext(hal=get_hal())

    tool = RichArgvTool()
    tool.init(ctx2)
    tool.on_key(ctx2, "KEY1")   # key 4 = Run (ADR-0022)
    time.sleep(0.3)
    screen = tool._output_screens[0]
    assert isinstance(screen, _FakeScreen)
    assert len(screen.lines) > 0
    tool.deinit(ctx2)


# ---------------------------------------------------------------------------
# cli_param_defs (flint-cli schema reuse)
# ---------------------------------------------------------------------------

def test_cli_param_defs_matches_init_params(tool, ctx):
    tool.init(ctx)
    defs = tool.cli_param_defs(ctx)
    assert [p.key for p in defs] == [p.key for p in tool._param_screen._params]
    tool.deinit(ctx)


def test_cli_param_defs_does_not_require_init(ctx):
    fresh = EchoTool()
    defs = fresh.cli_param_defs(ctx)
    assert any(p.key == "message" for p in defs)


def test_param_label_is_translated_from_catalog(ctx, tmp_path):
    from babel.messages.catalog import Catalog
    from babel.messages.mofile import write_mo
    from flint.core import i18n

    cat = Catalog(locale="xx")
    cat.add("Message", "Mensagem")
    mo = tmp_path / "xx" / "LC_MESSAGES"
    mo.mkdir(parents=True)
    with open(mo / "flint.mo", "wb") as fh:
        write_mo(fh, cat)
    i18n.set_language("xx", locale_dir=tmp_path)
    try:
        t = EchoTool()
        t.init(ctx)
        assert t._param_screen is not None
        assert t._param_screen._params[0].label == "Mensagem"
        assert t._load_yaml()["params"]["message"]["label"] == "Message"
        assert t.cli_param_defs(ctx)[0].label == "Message"
        t.deinit(ctx)
    finally:
        i18n.set_language("en")
