import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
import pytest_asyncio
from flint.web.server import FlintWebServer
from flint.input.remote_input import RemoteInput
from flint.core.registry import Registry
from flint.hal.factory import get_hal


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
    hal = get_hal()
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0, hal=hal)
    await srv.start()
    yield srv
    await srv.stop()


@pytest.mark.asyncio
async def test_get_cli_tools_excludes_shell_tools_by_default(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/cli/tools"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            ids = {t["id"] for t in data}
            assert "dig" not in ids


@pytest.mark.asyncio
async def test_get_cli_tools_lists_shell_tools_when_requested(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/cli/tools?shell=1"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            ids = {t["id"] for t in data}
            assert "dig" in ids


@pytest.mark.asyncio
async def test_ws_cli_non_upgrade_returns_text(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/ws/cli/dig"
        async with session.get(url) as r:
            assert r.status == 200
            text = await r.text()
            assert "WebSocket" in text
