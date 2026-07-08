import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient

from flint.cli.client import FlintCliClient


@pytest.fixture
async def fake_auth_server():
    """Simulates the real deployment: /api/auth/* POST routes live on their
    own aiohttp app / port, separate from the main GET/WS port (the real
    server's main port is a raw websockets listener that can't read POST
    bodies — see flint/web/server.py)."""
    async def login(request):
        return web.json_response({"token": "faketoken"})

    app = web.Application()
    app.router.add_post("/api/auth/login", login)
    server = TestServer(app)
    client = TestClient(server)
    await client.start_server()
    yield client
    await client.close()


@pytest.fixture
async def fake_server(fake_auth_server):
    async def tools(request):
        return web.json_response([{"id": "dig", "params": [
            {"key": "domain", "label": "Domain", "type": "string", "default": "",
             "required": True, "min": None, "max": None, "choices": [], "description": ""},
        ]}])

    async def auth_port(request):
        return web.json_response({"port": fake_auth_server.port})

    app = web.Application()
    app.router.add_get("/api/cli/tools", tools)
    app.router.add_get("/api/auth/port", auth_port)
    server = TestServer(app)
    client = TestClient(server)
    await client.start_server()
    yield client
    await client.close()


@pytest.mark.asyncio
async def test_fetch_schema_returns_tool_list(fake_server):
    cli = FlintCliClient(host="127.0.0.1", port=fake_server.port, token="t")
    schemas = await cli.fetch_schema()
    assert schemas[0]["id"] == "dig"
    assert schemas[0]["params"][0]["key"] == "domain"


@pytest.mark.asyncio
async def test_login_discovers_auth_port_then_logs_in(fake_server, fake_auth_server):
    """Regression test: login() must hit /api/auth/port on the main server
    first and POST to the port it returns — not the main port itself."""
    cli = FlintCliClient(host="127.0.0.1", port=fake_server.port)
    token = await cli.login("admin", "secret")
    assert token == "faketoken"
