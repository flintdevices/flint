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

_ICON = chr(0xF0AC)  # fa-globe


class WebServerRuntime:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._running = False
        self.ip = ""
        self.port = 0
        self._status_icons: list | None = None

    def bind_status_icons(self, icons: list) -> None:
        """Register the status-bar icon list so the globe reflects server state."""
        self._status_icons = icons

    @property
    def running(self) -> bool:
        return self._running

    def mark_running(self, loop: asyncio.AbstractEventLoop, ip: str, port: int) -> None:
        self._loop = loop
        self.ip = ip
        self.port = port
        self._running = True
        if self._status_icons is not None and _ICON not in self._status_icons:
            self._status_icons.append(_ICON)

    def mark_stopped(self) -> None:
        self._running = False
        self._loop = None
        if self._status_icons is not None:
            try:
                self._status_icons.remove(_ICON)
            except ValueError:
                pass

    def request_stop(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)


RUNTIME = WebServerRuntime()
