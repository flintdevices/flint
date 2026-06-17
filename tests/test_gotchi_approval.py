import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

import asyncio
import threading

from flint.gotchi.stats import GotchiStats

_APPROVAL_PORT = 17802  # ephemeral test port


def test_parse_approval_message_status():
    from flint.gotchi.protocol import parse_approval_message
    assert parse_approval_message("STATUS:APPROVE") == ("status", "APPROVE")


def test_parse_approval_message_message():
    from flint.gotchi.protocol import parse_approval_message
    assert parse_approval_message("MESSAGE:Edit: main.py") == ("message", "Edit: main.py")


def test_parse_approval_message_unknown_returns_none():
    from flint.gotchi.protocol import parse_approval_message
    assert parse_approval_message("OTHER:foo") is None
    assert parse_approval_message("") is None
    assert parse_approval_message("no colon") is None


async def test_approval_server_sends_button_approve():
    from flint.gotchi.protocol import run_approval_server

    received: list[str] = []
    done_calls: list[bool] = []
    event = asyncio.Event()
    result: list[str] = []

    def on_request(context: str) -> None:
        received.append(context)
        result.append("APPROVE")
        event.set()

    def on_done() -> None:
        done_calls.append(True)

    ready = asyncio.Event()
    server_task = asyncio.create_task(
        run_approval_server(_APPROVAL_PORT, on_request, on_done, event, result, ready_event=ready)
    )
    await asyncio.wait_for(ready.wait(), timeout=2.0)

    reader, writer = await asyncio.open_connection("127.0.0.1", _APPROVAL_PORT)
    writer.write(b"STATUS:APPROVE\nMESSAGE:Edit: main.py\n\n")
    await writer.drain()

    line = await asyncio.wait_for(reader.readline(), timeout=5.0)
    assert line == b"BUTTON:APPROVE\n"
    assert received == ["Edit: main.py"]
    assert done_calls == [True]

    writer.close()
    server_task.cancel()
    try:
        await server_task
    except asyncio.CancelledError:
        pass


async def test_approval_server_sends_button_deny():
    from flint.gotchi.protocol import run_approval_server

    event = asyncio.Event()
    result: list[str] = []
    done_calls: list[bool] = []

    def on_request(context: str) -> None:
        result.append("DENY")
        event.set()

    def on_done() -> None:
        done_calls.append(True)

    ready = asyncio.Event()
    server_task = asyncio.create_task(
        run_approval_server(_APPROVAL_PORT + 1, on_request, on_done, event, result, ready_event=ready)
    )
    await asyncio.wait_for(ready.wait(), timeout=2.0)

    reader, writer = await asyncio.open_connection("127.0.0.1", _APPROVAL_PORT + 1)
    writer.write(b"STATUS:APPROVE\nMESSAGE:Bash: rm -rf /tmp/foo\n\n")
    await writer.drain()

    line = await asyncio.wait_for(reader.readline(), timeout=5.0)
    assert line == b"BUTTON:DENY\n"
    assert done_calls == [True]

    writer.close()
    server_task.cancel()
    try:
        await server_task
    except asyncio.CancelledError:
        pass


def _make_runtime():
    from flint.gotchi.runtime import GotchiRuntime
    rt = GotchiRuntime.__new__(GotchiRuntime)
    rt._status_icons = None
    rt._running = False
    rt._stats = GotchiStats()
    rt._session_tool_calls = 0
    rt._status = "idle"
    rt._last_tool = ""
    rt._ctx = None
    rt._thread = None
    rt._loop = None
    rt._error = None
    rt._lock = threading.Lock()
    rt._approval_pending = False
    rt._approval_context = ""
    rt._approval_result = []
    rt._approval_event = None
    return rt


def test_approval_pending_false_by_default():
    rt = _make_runtime()
    assert rt.approval_pending is False


def test_on_approval_request_sets_pending():
    rt = _make_runtime()
    rt.on_approval_request("Edit: main.py")
    assert rt.approval_pending is True
    assert rt.approval_context == "Edit: main.py"


def test_respond_approval_true_sets_approve():
    rt = _make_runtime()
    rt.on_approval_request("Bash: git push")
    rt.respond_approval(True)
    assert rt._approval_result == ["APPROVE"]
    assert rt.approval_pending is False


def test_respond_approval_false_sets_deny():
    rt = _make_runtime()
    rt.on_approval_request("Bash: rm -rf /")
    rt.respond_approval(False)
    assert rt._approval_result == ["DENY"]
    assert rt.approval_pending is False


def test_respond_approval_noop_when_not_pending():
    rt = _make_runtime()
    rt.respond_approval(True)  # no-op: not pending
    assert rt._approval_result == []


def test_on_approval_done_clears_state():
    rt = _make_runtime()
    rt.on_approval_request("Edit: foo.py")
    rt.on_approval_done()
    assert rt.approval_pending is False
    assert rt.approval_context == ""
