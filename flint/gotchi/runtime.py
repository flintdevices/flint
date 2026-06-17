from __future__ import annotations

import asyncio
import threading
from datetime import date
from typing import Any

from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service
from flint.gotchi.stats import GotchiStats, end_session, load_stats, save_stats, start_session, tier_for
from flint.gotchi.protocol import run_server

GOTCHI_TCP_PORT = 7801
_ICON = chr(0xF1AE)


@flint_background_service
class GotchiRuntime(BackgroundServiceRuntime):
    _ICON = _ICON

    def __init__(self) -> None:
        super().__init__()
        self._running = False
        self._stats = GotchiStats()
        self._session_tool_calls = 0
        self._status = "idle"
        self._last_tool = ""
        self._ctx: Any = None
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._error: str | None = None
        self._lock = threading.Lock()
        self._approval_pending: bool = False
        self._approval_context: str = ""
        self._approval_result: list[str] = []
        self._approval_event: asyncio.Event | None = None

    @property
    def status(self) -> str:
        return self._status

    @property
    def last_tool(self) -> str:
        return self._last_tool

    @property
    def session_tool_calls(self) -> int:
        return self._session_tool_calls

    @property
    def stats(self) -> GotchiStats:
        with self._lock:
            return self._stats

    @property
    def tier(self) -> int:
        return tier_for(self._stats.lifetime_tool_calls)

    @property
    def connected(self) -> bool:
        return self._running

    @property
    def approval_pending(self) -> bool:
        with self._lock:
            return self._approval_pending

    @property
    def approval_context(self) -> str:
        with self._lock:
            return self._approval_context

    def on_approval_request(self, context: str) -> None:
        with self._lock:
            self._approval_pending = True
            self._approval_context = context

    def on_approval_done(self) -> None:
        with self._lock:
            self._approval_pending = False
            self._approval_context = ""

    def respond_approval(self, approved: bool) -> None:
        with self._lock:
            if not self._approval_pending:
                return
            self._approval_result.clear()
            self._approval_result.append("APPROVE" if approved else "DENY")
            self._approval_pending = False
            loop = self._loop
            event = self._approval_event
        if loop is not None and event is not None:
            loop.call_soon_threadsafe(event.set)

    def on_tool_event(self, tool_name: str) -> None:
        with self._lock:
            today = date.today().isoformat()
            self._stats = start_session(self._stats, today)
            self._session_tool_calls += 1
            self._last_tool = tool_name
            self._status = "thinking"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)

    def on_session_end(self) -> None:
        with self._lock:
            calls = self._session_tool_calls
            self._stats = end_session(self._stats, calls)
            self._session_tool_calls = 0
            self._status = "idle"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)

    def start(self, ctx: Any) -> None:
        if self._running:
            return
        self._ctx = ctx
        with self._lock:
            self._stats = load_stats(ctx.hal, ctx)
        self._running = True
        self._add_icon()
        self._thread = threading.Thread(target=self._run_tcp, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._remove_icon()

    def _run_tcp(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._run_servers())
        except Exception as exc:
            self._error = str(exc)
        finally:
            self._loop = None
            self._approval_event = None
            self._running = False

    async def _run_servers(self) -> None:
        from flint.gotchi.protocol import run_approval_server, GOTCHI_APPROVAL_PORT
        self._approval_event = asyncio.Event()
        await asyncio.gather(
            run_server(GOTCHI_TCP_PORT, self.on_tool_event, self.on_session_end),
            run_approval_server(
                GOTCHI_APPROVAL_PORT,
                self.on_approval_request,
                self.on_approval_done,
                self._approval_event,
                self._approval_result,
            ),
        )

    def should_autostart(self, ctx: Any) -> bool:
        return False

    def autostart(self, ctx: Any) -> None:
        pass


CLAUDEGOTCHI_RUNTIME = GotchiRuntime()
