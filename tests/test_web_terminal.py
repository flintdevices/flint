import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from flint.web.server import FlintWebServer
from flint.web.terminal import ShellSession
from flint.input.remote_input import RemoteInput
from flint.core.registry import Registry


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def remote_input():
    return RemoteInput()


@pytest_asyncio.fixture
async def server(registry, remote_input):
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0)
    await srv.start()
    yield srv
    await srv.stop()


# ── Static file serving ──

@pytest.mark.asyncio
async def test_xterm_js_served(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/xterm.min.js"
        async with session.get(url) as r:
            assert r.status == 200
            assert "javascript" in r.headers.get("Content-Type", "")


@pytest.mark.asyncio
async def test_xterm_css_served(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/xterm.css"
        async with session.get(url) as r:
            assert r.status == 200
            assert "css" in r.headers.get("Content-Type", "")


@pytest.mark.asyncio
async def test_xterm_fit_addon_served(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/xterm-addon-fit.min.js"
        async with session.get(url) as r:
            assert r.status == 200
            assert "javascript" in r.headers.get("Content-Type", "")


# ── /ws/shell endpoint reachable ──

@pytest.mark.asyncio
async def test_ws_shell_non_upgrade_returns_text(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/ws/shell"
        async with session.get(url) as r:
            assert r.status == 200
            text = await r.text()
            assert "WebSocket" in text


# ── ShellSession unit tests (PTY mocked) ──

@pytest.mark.asyncio
async def test_shell_session_relays_output():
    """ShellSession sends PTY output to the WebSocket."""
    ws = AsyncMock()
    ws.__aiter__ = MagicMock(return_value=iter([]))

    # Patch pty.fork so no real subprocess is spawned
    fake_fd = 99
    with patch("flint.web.terminal.shell_pty.pty.fork", return_value=(12345, fake_fd)), \
         patch("flint.web.terminal.shell_pty.os.execvpe"), \
         patch("flint.web.terminal.shell_pty.os.fdopen"), \
         patch("asyncio.get_running_loop") as mock_loop, \
         patch("flint.web.terminal.shell_pty.fcntl.ioctl"), \
         patch("flint.web.terminal.shell_pty.os.close"), \
         patch("flint.web.terminal.shell_pty.os.kill"), \
         patch("flint.web.terminal.shell_pty.os.waitpid"):

        loop = MagicMock()
        mock_loop.return_value = loop

        # Simulate connect_read_pipe returning a reader that yields one chunk then EOF
        reader = MagicMock()
        reader.read = AsyncMock(side_effect=[b"hello\r\n", b""])
        transport = MagicMock()
        transport.close = MagicMock()

        async def fake_connect_read_pipe(proto_factory, pipe):
            return transport, proto_factory()

        loop.connect_read_pipe = fake_connect_read_pipe
        loop.run_in_executor = AsyncMock(return_value=None)

        session = ShellSession(ws)
        session._reader = reader
        session._fd = fake_fd
        session._pid = 12345
        session._write_transport = transport

        # Run the relay directly
        await session._relay_output()

        ws.send.assert_any_call(b"hello\r\n")


@pytest.mark.asyncio
async def test_shell_session_close_kills_process():
    """ShellSession.close() terminates the child process."""
    ws = AsyncMock()

    with patch("flint.web.terminal.shell_pty.os.kill") as mock_kill, \
         patch("flint.web.terminal.shell_pty.os.close"), \
         patch("asyncio.get_running_loop") as mock_loop:

        loop = MagicMock()
        loop.run_in_executor = AsyncMock(return_value=(0, 0))
        mock_loop.return_value = loop

        session = ShellSession(ws)
        session._pid = 9999
        session._fd = 10
        session._write_transport = MagicMock()

        await session.close()

        mock_kill.assert_called_once_with(9999, __import__("signal").SIGTERM)


@pytest.mark.asyncio
async def test_shell_session_resize_updates_pty():
    """ShellSession.resize() calls ioctl on the PTY fd."""
    ws = AsyncMock()
    session = ShellSession(ws)
    session._fd = 5

    with patch("flint.web.terminal.shell_pty.fcntl.ioctl") as mock_ioctl, \
         patch("flint.web.terminal.shell_pty.struct.pack", return_value=b"\x00" * 8) as mock_pack:
        session.resize(120, 40)
        mock_pack.assert_called_once()
        mock_ioctl.assert_called_once()


@pytest.mark.asyncio
async def test_index_html_contains_terminal_tab(server):
    """index.html must include the terminal tab markup and reference app.js."""
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/"
        async with session.get(url) as r:
            text = await r.text()
            assert "TERMINAL" in text
            assert "xterm.min.js" in text
            assert "app.js" in text  # WS logic is in app.js after the split
        # /ws/shell reference is now in app.js, not index.html
        async with session.get(f"http://127.0.0.1:{server.port}/app.js") as r:
            js_text = await r.text()
            assert "/ws/shell" in js_text


@pytest.mark.asyncio
async def test_status_includes_file_api_port(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/status"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert "file_api_port" in data
            assert isinstance(data["file_api_port"], int)
            assert data["file_api_port"] > 0


@pytest.mark.asyncio
async def test_index_html_contains_files_tab(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/"
        async with session.get(url) as r:
            text = await r.text()
            assert 'data-tab="files"' in text
            assert 'id="panel-files"' in text
