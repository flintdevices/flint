import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
import pytest_asyncio
from flint.web.server import FlintWebServer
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


@pytest.mark.asyncio
async def test_get_tools(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/tools"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert isinstance(data, list)
            assert any(t["id"] == "dummy" for t in data)


@pytest.mark.asyncio
async def test_get_categories(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/categories"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert isinstance(data, list)
            assert len(data) > 0


@pytest.mark.asyncio
async def test_get_status(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/status"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert "uptime" in data
            assert "tool_count" in data
            assert isinstance(data["tool_count"], int)


@pytest.mark.asyncio
async def test_get_index(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/"
        async with session.get(url) as r:
            assert r.status == 200
            text = await r.text()
            assert "<html" in text.lower()
