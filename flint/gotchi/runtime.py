from __future__ import annotations

import asyncio
import threading
import time
from datetime import date
from typing import Any

from flint import notifications as _notif
from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service
from flint.gotchi.stats import GotchiStats, end_session, load_stats, save_stats, start_session, tier_for
from flint.gotchi.session import SessionInfo, infer_client

GOTCHI_TCP_PORT = 7801
_ICON = chr(0xF1AE)
_ICON_ALERT = chr(0xF071)  # fa-triangle-exclamation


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
        self._error: str | None = None  # guarded by _lock
        self._lock = threading.Lock()
        self._approval_pending: bool = False
        self._approval_context: str = ""
        self._approval_result: list[str] = []
        self._approval_event: asyncio.Event | None = None
        self._approval_started_at: float = 0.0
        self._sessions: dict[str, SessionInfo] = {}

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
            self._approval_started_at = time.monotonic()
        _notif.post("codegotchi", "Approve tool use?")
        self._switch_icon(_ICON_ALERT)

    _APPROVAL_TIMEOUT = 60.0

    def tick_approval_timeout(self) -> None:
        with self._lock:
            if not self._approval_pending:
                return
            if time.monotonic() - self._approval_started_at >= self._APPROVAL_TIMEOUT:
                self._approval_pending = False
                self._approval_context = ""
        if not self._approval_pending:
            self._restore_normal_icon()
        self.tick_sessions()

    def on_approval_done(self) -> None:
        with self._lock:
            self._approval_pending = False
            self._approval_context = ""
        self._restore_normal_icon()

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
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass
        self._restore_normal_icon()

    def _restore_normal_icon(self) -> None:
        """Remove both gotchi glyphs then add the normal one back."""
        if self._status_icons is None:
            return
        for glyph in (_ICON, _ICON_ALERT):
            try:
                self._status_icons.remove(glyph)
            except ValueError:
                pass
        self._status_icons.append(_ICON)

    def on_tool_event(self, conn_id: str, tool_name: str) -> None:
        with self._lock:
            today = date.today().isoformat()
            self._stats = start_session(self._stats, today)
            self._session_tool_calls += 1
            self._last_tool = tool_name
            self._status = "thinking"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)
            if conn_id not in self._sessions:
                self._sessions[conn_id] = SessionInfo(
                    id=conn_id,
                    client=infer_client(tool_name),
                )
            sess = self._sessions[conn_id]
            if sess.client == "unknown":
                inferred = infer_client(tool_name)
                if inferred != "unknown":
                    sess.client = inferred
            sess.tool_calls += 1
            sess.last_tool = tool_name
            sess.status = "active"
        _notif.post("codegotchi", tool_name)

    def on_session_end(self, conn_id: str) -> None:
        with self._lock:
            calls = self._session_tool_calls
            old_tier = tier_for(self._stats.lifetime_tool_calls)
            self._stats = end_session(self._stats, calls)
            new_tier = tier_for(self._stats.lifetime_tool_calls)
            self._session_tool_calls = 0
            self._status = "idle"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)
            if conn_id in self._sessions:
                self._sessions[conn_id].status = "ended"
                self._sessions[conn_id].ended_at = time.monotonic()
        tool_word = "tool" if calls == 1 else "tools"
        _notif.post("codegotchi", f"Session done — {calls} {tool_word}")
        if new_tier > old_tier:
            _notif.post("codegotchi", f"Level up! Tier {new_tier}")

    _SESSION_ENDED_TTL = 600.0  # 10 minutes

    def tick_sessions(self) -> None:
        now = time.monotonic()
        with self._lock:
            to_remove = [
                sid for sid, s in self._sessions.items()
                if s.status == "ended"
                and s.ended_at is not None
                and now - s.ended_at >= self._SESSION_ENDED_TTL
            ]
            for sid in to_remove:
                del self._sessions[sid]

    def sessions_snapshot(self) -> list[SessionInfo]:
        with self._lock:
            return list(self._sessions.values())

    def dismiss_session(self, conn_id: str) -> None:
        with self._lock:
            self._sessions.pop(conn_id, None)

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error

    def start(self, ctx: Any) -> None:
        # Join any previous thread so we don't race for the TCP port (#1, #2)
        if self._thread is not None and self._thread.is_alive():
            return
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self._ctx = ctx
        with self._lock:
            self._error = None
        self._running = True
        self._status = "connecting"
        self._add_icon()
        self._thread = threading.Thread(target=self._run_tcp, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._status = "stopped"
        loop = self._loop
        if loop is not None:
            loop.call_soon_threadsafe(self._cancel_and_stop)
        if self._status_icons is not None:
            for glyph in (_ICON, _ICON_ALERT):
                try:
                    self._status_icons.remove(glyph)
                except ValueError:
                    pass
        # Join so the caller (start/KEY1) can safely re-bind the port
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _cancel_and_stop(self) -> None:
        """Cancel all pending asyncio tasks then stop the loop (avoids 'Future not completed')."""
        loop = self._loop
        if loop is None:
            return
        tasks = asyncio.all_tasks(loop)
        for task in tasks:
            task.cancel()

        async def _wait_and_stop() -> None:
            await asyncio.gather(*asyncio.all_tasks(loop) - {asyncio.current_task()}, return_exceptions=True)
            loop.stop()

        loop.create_task(_wait_and_stop())

    def _run_tcp(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            # load_stats deferred here so init() stays under 16 ms (#4)
            with self._lock:
                if self._ctx is not None:
                    self._stats = load_stats(self._ctx.hal, self._ctx)
            self._status = "connected"
            self._loop.run_until_complete(self._run_servers())
        except asyncio.CancelledError:
            pass  # normal shutdown path triggered by stop() → _cancel_and_stop()
        except Exception as exc:
            with self._lock:
                self._error = str(exc)  # (#3)
            self._status = "error"  # (#7)
        finally:
            with self._lock:
                self._loop = None
                self._approval_event = None
            self._running = False

    async def _run_servers(self) -> None:
        from flint.gotchi.protocol import run_approval_server, GOTCHI_APPROVAL_PORT, run_server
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


CODEGOTCHI_RUNTIME = GotchiRuntime()
