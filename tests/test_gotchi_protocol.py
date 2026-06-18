def test_parse_tool_message():
    from flint.gotchi.protocol import parse_message
    result = parse_message("TOOL:Bash")
    assert result == ("tool", "Bash")


def test_parse_tool_message_with_underscores():
    from flint.gotchi.protocol import parse_message
    result = parse_message("TOOL:computer_use")
    assert result == ("tool", "computer_use")


def test_parse_session_end():
    from flint.gotchi.protocol import parse_message
    result = parse_message("SESSION:END")
    assert result == ("session_end", "")


def test_parse_unknown_returns_none():
    from flint.gotchi.protocol import parse_message
    assert parse_message("UNKNOWN:foo") is None
    assert parse_message("") is None
    assert parse_message("no colon") is None


def test_run_server_uses_reuse_address():
    import asyncio
    from unittest.mock import patch, AsyncMock, MagicMock
    from flint.gotchi.protocol import run_server

    calls = []

    async def fake_start_server(handler, host, port, **kwargs):
        calls.append(kwargs)
        server = MagicMock()
        server.__aenter__ = AsyncMock(return_value=server)
        server.__aexit__ = AsyncMock(return_value=False)
        server.serve_forever = AsyncMock(side_effect=asyncio.CancelledError())
        return server

    async def _run():
        with patch("asyncio.start_server", side_effect=fake_start_server):
            try:
                await run_server(19901, lambda t: None, lambda: None)
            except (asyncio.CancelledError, Exception):
                pass

    asyncio.run(_run())
    assert calls, "asyncio.start_server was not called"
    assert calls[0].get("reuse_address") is True, \
        f"run_server did not pass reuse_address=True; kwargs={calls[0]}"


def test_run_server_handle_closes_writer_with_wait_closed():
    """Fix #6: run_server's handle() must call writer.wait_closed() in finally block."""
    import inspect
    from flint.gotchi.protocol import run_server
    src = inspect.getsource(run_server)
    assert "wait_closed" in src, \
        "run_server handle() is missing writer.wait_closed() — in-flight writes may be interrupted"
