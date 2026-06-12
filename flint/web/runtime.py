"""Shared web-server runtime state.

Both the autostart path (flint/main.py) and the Web Server tool screen
(tools/system/web_server_tool.py) may bring the server up. They are different
threads with different event loops, so a process-wide singleton is the single
source of truth for "is the web server running, where, and how do I stop it".

Without this, the tool screen showed STATUS: STOPPED while an autostart server
was actually serving, and pressing START would try to bind an already-used port.
"""
from __future__ import annotations

import asyncio

from flint.config import WEB_AUTO
from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service


@flint_background_service
class WebServerRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF0AC)  # fa-globe

    def __init__(self) -> None:
        super().__init__()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._running = False
        self.ip = ""
        self.port = 0

    @property
    def running(self) -> bool:
        return self._running

    def mark_running(self, loop: asyncio.AbstractEventLoop, ip: str, port: int) -> None:
        self._loop = loop
        self.ip = ip
        self.port = port
        self._running = True
        self._add_icon()

    def mark_stopped(self) -> None:
        self._running = False
        self._loop = None
        self._remove_icon()

    def request_stop(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)

    def should_autostart(self, ctx) -> bool:
        if WEB_AUTO:
            return True
        try:
            return ctx.hal.storage_get(None, "web_server", "autostart") == "1"
        except Exception:
            return False

    def autostart(self, ctx) -> None:
        from flint.web.autostart import start as web_start
        web_start(ctx.registry, ctx.screen_cast, ctx.remote_input, hal=ctx.hal)


RUNTIME = WebServerRuntime()
