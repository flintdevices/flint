from __future__ import annotations

import json
from typing import AsyncIterator

import aiohttp


class FlintCliError(Exception):
    pass


class FlintCliClient:
    def __init__(self, host: str, port: int, token: str | None = None) -> None:
        self._host = host
        self._port = port
        self._token = token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    async def fetch_schema(self, include_shell: bool = False) -> list[dict]:
        url = f"http://{self._host}:{self._port}/api/cli/tools"
        if include_shell:
            url += "?shell=1"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=self._headers()) as r:
                if r.status != 200:
                    raise FlintCliError(f"failed to fetch schema: HTTP {r.status}")
                return await r.json()

    async def _auth_port(self, session: aiohttp.ClientSession) -> int:
        """The /api/auth/* POST endpoints are served by a separate aiohttp app on
        its own ephemeral port — the main port is a raw websockets server that
        can't read POST bodies (see flint/web/server.py's process_request /
        static/login.html for the same discovery dance)."""
        url = f"http://{self._host}:{self._port}/api/auth/port"
        async with session.get(url) as r:
            if r.status != 200:
                raise FlintCliError(f"failed to discover auth port: HTTP {r.status}")
            data = await r.json()
            return int(data["port"])

    async def login(self, username: str, password: str) -> str:
        async with aiohttp.ClientSession() as session:
            auth_port = await self._auth_port(session)
            url = f"http://{self._host}:{auth_port}/api/auth/login"
            async with session.post(url, json={"username": username, "password": password}) as r:
                if r.status != 200:
                    raise FlintCliError(f"login failed: HTTP {r.status}")
                data = await r.json()
                return data["token"]

    async def run(self, tool_id: str, args: dict) -> AsyncIterator[dict]:
        url = f"ws://{self._host}:{self._port}/ws/cli/{tool_id}"
        if self._token:
            url += f"?token={self._token}"
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(url) as ws:
                await ws.send_str(json.dumps({"args": args}))
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        event = json.loads(msg.data)
                        yield event
                        if event.get("type") in ("exit", "error"):
                            break

    async def send_stop(self, ws) -> None:
        await ws.send_str(json.dumps({"type": "stop"}))
