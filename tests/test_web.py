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
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0)
    await srv.start()
    yield srv
    await srv.stop()


@pytest_asyncio.fixture
async def server_with_hal(registry, remote_input):
    hal = get_hal()
    srv = FlintWebServer(registry=registry, remote_input=remote_input, port=0, hal=hal)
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


@pytest.mark.asyncio
async def test_get_sysinfo_without_hal_returns_empty(server):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server.port}/api/sysinfo"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert data == {}


@pytest.mark.asyncio
async def test_get_sysinfo_with_hal_returns_all_fields(server_with_hal):
    import aiohttp
    expected_keys = {
        "cpu_percent", "cpu_temp",
        "mem_percent", "mem_used_mb", "mem_total_mb",
        "disk_percent", "disk_used_gb", "disk_total_gb",
        "load_avg", "uptime", "interfaces",
    }
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server_with_hal.port}/api/sysinfo"
        async with session.get(url) as r:
            assert r.status == 200
            data = await r.json()
            assert expected_keys == set(data.keys())


@pytest.mark.asyncio
async def test_sysinfo_cpu_percent_in_range(server_with_hal):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server_with_hal.port}/api/sysinfo"
        async with session.get(url) as r:
            data = await r.json()
            assert 0.0 <= data["cpu_percent"] <= 100.0


@pytest.mark.asyncio
async def test_sysinfo_mem_used_not_exceed_total(server_with_hal):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server_with_hal.port}/api/sysinfo"
        async with session.get(url) as r:
            data = await r.json()
            assert data["mem_used_mb"] <= data["mem_total_mb"]


@pytest.mark.asyncio
async def test_sysinfo_interfaces_is_list_of_dicts(server_with_hal):
    import aiohttp
    async with aiohttp.ClientSession() as session:
        url = f"http://127.0.0.1:{server_with_hal.port}/api/sysinfo"
        async with session.get(url) as r:
            data = await r.json()
            assert isinstance(data["interfaces"], list)
            for iface in data["interfaces"]:
                assert "name" in iface and "ip" in iface
