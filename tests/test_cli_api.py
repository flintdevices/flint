import os
os.environ["FLINT_MOCK_HAL"] = "1"

import asyncio
import json
import threading
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.core.tool import flint_tool
from flint.hal.factory import get_hal
from flint.web.cli_api import (
    CliDispatcher,
    CliSession,
    InvalidParamsError,
    NotCliCapableError,
    ToolBusyError,
)


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def dispatcher(registry, ctx):
    return CliDispatcher(registry, ctx)


def test_shell_tool_excluded_by_default(dispatcher):
    schemas = dispatcher.list_schemas()
    ids = {s["id"] for s in schemas}
    assert "dig" not in ids  # ShellTool subclass, Track 1, hidden unless include_shell=True


def test_shell_tool_is_cli_capable(dispatcher):
    schemas = dispatcher.list_schemas(include_shell=True)
    ids = {s["id"] for s in schemas}
    assert "dig" in ids  # ShellTool subclass, Track 1, automatic


def test_shell_tool_schema_has_params(dispatcher):
    schemas = dispatcher.list_schemas(include_shell=True)
    dig = next(s for s in schemas if s["id"] == "dig")
    assert isinstance(dig["params"], list)
    assert len(dig["params"]) > 0


def test_pure_ui_tool_is_not_cli_capable(dispatcher):
    schemas = dispatcher.list_schemas()
    ids = {s["id"] for s in schemas}
    assert "settings" not in ids


def test_get_schema_for_unknown_tool_raises(dispatcher):
    with pytest.raises(NotCliCapableError):
        dispatcher.get_schema("does_not_exist")


def test_track2_tool_with_cli_params_is_capable(registry, ctx):
    @flint_tool
    class FakeTrack2:
        id = "fake_track2"
        name = "Fake"
        category = "Test"
        icon = None
        cli_params = []

        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img, theme=None): pass
        def cli_run(self, ctx, args, emit, should_stop): pass

    registry._tools["fake_track2"] = FakeTrack2()
    dispatcher = CliDispatcher(registry, ctx)
    ids = {s["id"] for s in dispatcher.list_schemas()}
    assert "fake_track2" in ids


def test_track2_tool_exception_reports_nonzero_exit(registry, ctx):
    @flint_tool
    class FakeTrack2Failing:
        id = "fake_track2_failing"
        name = "Fake"
        category = "Test"
        icon = None
        cli_params = []

        def init(self, ctx): pass
        def deinit(self, ctx): pass
        def render(self, draw, img, theme=None): pass

        def cli_run(self, ctx, args, emit, should_stop):
            raise RuntimeError("boom")

    registry._tools["fake_track2_failing"] = FakeTrack2Failing()
    dispatcher = CliDispatcher(registry, ctx)

    events = []
    done = threading.Event()

    def emit(ev):
        events.append(ev)
        if ev["type"] == "exit":
            done.set()

    dispatcher.start_run("fake_track2_failing", {}, emit, lambda: False)
    assert done.wait(timeout=2.0)
    assert events[-1] == {"type": "exit", "code": 1}


# ---------------------------------------------------------------------------
# Track 1 execution (ShellTool)
# ---------------------------------------------------------------------------

def test_run_shell_tool_emits_lines_and_exit(dispatcher, ctx):
    class FakeRunner:
        def run(self, argv, on_line, is_killed):
            on_line("line one")
            on_line("line two")
            return 0

    ctx.process_runner = FakeRunner()
    events = []
    done = threading.Event()

    def emit(ev):
        events.append(ev)
        if ev["type"] == "exit":
            done.set()

    dispatcher.start_run("dig", {"domain": "example.com"}, emit, lambda: False)
    assert done.wait(timeout=2.0)
    assert {"type": "line", "text": "line one"} in events
    assert {"type": "line", "text": "line two"} in events
    assert events[-1] == {"type": "exit", "code": 0}


def test_run_shell_tool_rejects_invalid_param(dispatcher):
    with pytest.raises(InvalidParamsError):
        dispatcher.start_run("dig", {"domain": ""}, lambda ev: None, lambda: False)


def test_run_shell_tool_twice_concurrently_raises_busy(dispatcher, ctx):
    class SlowRunner:
        def run(self, argv, on_line, is_killed):
            while not is_killed():
                time.sleep(0.05)
            return 1

    ctx.process_runner = SlowRunner()
    dispatcher.start_run("dig", {"domain": "example.com"}, lambda ev: None, lambda: False)
    with pytest.raises(ToolBusyError):
        dispatcher.start_run("dig", {"domain": "example.com"}, lambda ev: None, lambda: False)
    dispatcher.stop_run("dig")


# ---------------------------------------------------------------------------
# CliSession (WS bridge)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cli_session_relays_line_and_exit_events(dispatcher, ctx):
    class FakeRunner:
        def run(self, argv, on_line, is_killed):
            on_line("hello")
            return 0

    ctx.process_runner = FakeRunner()

    ws = AsyncMock()
    ws.__aiter__ = MagicMock(return_value=iter([]))  # client sends nothing, then disconnects

    session = CliSession(dispatcher, ws)
    await session.run("dig", {"domain": "example.com"})

    sent = [json.loads(c.args[0]) for c in ws.send.await_args_list]
    assert {"type": "line", "text": "hello"} in sent
    assert sent[-1] == {"type": "exit", "code": 0}


@pytest.mark.asyncio
async def test_cli_session_not_capable_sends_error_and_returns(dispatcher):
    ws = AsyncMock()
    ws.__aiter__ = MagicMock(return_value=iter([]))
    session = CliSession(dispatcher, ws)
    await session.run("does_not_exist", {})
    sent = [json.loads(c.args[0]) for c in ws.send.await_args_list]
    assert sent == [{"type": "error", "error": "not_cli_capable"}]


@pytest.mark.asyncio
async def test_watch_for_stop_offloads_blocking_stop_run_to_executor():
    """dispatcher.stop_run() can block on Thread.join() (ShellTool._kill_proc)
    while the underlying process exits. _watch_for_stop must run it off-thread
    so a slow stop never stalls the shared server event loop (screen cast,
    other WS sessions)."""

    class BlockingDispatcher:
        def __init__(self) -> None:
            self.calls = 0

        def stop_run(self, tool_id: str) -> None:
            self.calls += 1
            time.sleep(0.3)

    class FakeWS:
        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            yield json.dumps({"type": "stop"})

    dispatcher = BlockingDispatcher()
    session = CliSession(dispatcher, FakeWS())

    ticks = {"n": 0}

    async def heartbeat():
        while True:
            ticks["n"] += 1
            await asyncio.sleep(0.02)

    hb_task = asyncio.create_task(heartbeat())
    await session._watch_for_stop("dig")
    hb_task.cancel()
    try:
        await hb_task
    except asyncio.CancelledError:
        pass

    assert dispatcher.calls >= 1
    # A blocking in-loop call would starve the heartbeat for the whole 0.3s
    # window; run_in_executor lets it keep ticking roughly every 0.02s.
    assert ticks["n"] >= 8
