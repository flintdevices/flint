import asyncio
import pytest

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
