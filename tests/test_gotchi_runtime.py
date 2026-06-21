import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import pytest
from flint.hal.factory import get_hal
from flint.core.context import FlintContext
from flint.gotchi.stats import GotchiStats


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _make_runtime():
    from flint.gotchi.runtime import GotchiRuntime
    rt = GotchiRuntime.__new__(GotchiRuntime)
    rt._status_icons = None
    rt._running = False
    rt._stats = GotchiStats()
    rt._session_tool_calls = 0
    rt._status = "idle"
    rt._last_tool = ""
    rt._ctx = None
    rt._thread = None
    rt._loop = None
    rt._error = None
    rt._lock = threading.Lock()
    rt._approval_pending = False
    rt._approval_context = ""
    rt._approval_result = []
    rt._approval_event = None
    rt._approval_started_at = 0.0
    rt._sessions = {}
    return rt


def test_singleton_exists():
    from flint.gotchi.runtime import CODEGOTCHI_RUNTIME
    assert CODEGOTCHI_RUNTIME is not None


def test_should_autostart_returns_false(ctx):
    rt = _make_runtime()
    assert rt.should_autostart(ctx) is False


def test_on_tool_event_increments_counter():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    assert rt._session_tool_calls == 1
    assert rt._last_tool == "Bash"
    assert rt._status == "thinking"


def test_on_tool_event_multiple():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Read")
    rt.on_tool_event("10.0.0.1:5000", "Write")
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    assert rt._session_tool_calls == 3


def test_on_session_end_resets_counter():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    assert rt._session_tool_calls == 0
    assert rt._status == "idle"


def test_on_session_end_accumulates_lifetime_tool_calls():
    rt = _make_runtime()
    rt._stats = GotchiStats(lifetime_tool_calls=50)
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Read")
    rt.on_session_end("10.0.0.1:5000")
    assert rt._stats.lifetime_tool_calls == 52


def test_status_property():
    rt = _make_runtime()
    assert rt.status == "idle"
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    assert rt.status == "thinking"


def test_tier_property():
    rt = _make_runtime()
    assert rt.tier == 0
    rt._stats = GotchiStats(lifetime_tool_calls=500)
    assert rt.tier == 2


def test_running_is_false_after_tcp_thread_raises():
    """Regression: _running stayed True after _run_tcp raised, blocking all retries."""
    from unittest.mock import patch
    from flint.gotchi.runtime import GotchiRuntime
    rt = GotchiRuntime.__new__(GotchiRuntime)
    rt._status_icons = None
    rt._running = False
    rt._stats = GotchiStats()
    rt._session_tool_calls = 0
    rt._status = "idle"
    rt._last_tool = ""
    rt._ctx = None
    rt._thread = None
    rt._loop = None
    rt._error = None
    rt._lock = threading.Lock()
    rt._approval_pending = False
    rt._approval_context = ""
    rt._approval_result = []
    rt._approval_event = None
    rt._approval_started_at = 0.0
    rt._sessions = {}

    # Patch _add_icon/_remove_icon to be no-ops
    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"):
        # Patch run_server to raise immediately
        with patch("flint.gotchi.protocol.run_server", side_effect=OSError("port in use")):
            rt._running = True
            rt._run_tcp()  # runs synchronously in this thread

    assert rt._running is False, "_running must be reset to False when TCP thread crashes"
    assert "port in use" in (rt._error or ""), "_error must record the exception"


def test_stop_does_not_raise_event_loop_stopped_before_future():
    """Regression: loop.stop() while asyncio.wait_for() is pending raises RuntimeError.
    Fix: cancel all tasks before stopping the loop."""
    import asyncio
    import time
    from unittest.mock import patch

    rt = _make_runtime()
    error_seen = []

    async def fake_run_servers():
        # Simulate the approval server blocking on wait_for
        ev = asyncio.Event()
        try:
            await asyncio.wait_for(ev.wait(), timeout=60.0)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass

    original_run_tcp = rt._run_tcp.__func__

    def patched_run_tcp(self_rt):
        try:
            original_run_tcp(self_rt)
        except RuntimeError as e:
            error_seen.append(str(e))

    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"), \
         patch.object(rt, "_run_servers", fake_run_servers):
        import types
        rt._run_tcp = types.MethodType(patched_run_tcp, rt)
        rt.start(FlintContext(hal=get_hal()))
        time.sleep(0.15)  # let the server enter wait_for
        rt.stop()         # must cancel tasks, not raw loop.stop()

    assert not error_seen, \
        f"stop() raised RuntimeError: {error_seen[0]!r} — tasks must be cancelled before loop.stop()"


def test_status_is_error_after_tcp_thread_raises():
    """Fix #7: _status must not stay 'connected' when _run_tcp raises."""
    from unittest.mock import patch
    rt = _make_runtime()
    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"):
        with patch("flint.gotchi.protocol.run_server", side_effect=OSError("port in use")):
            rt._running = True
            rt._status = "connected"
            rt._run_tcp()
    assert rt._status != "connected", "_status must not stay 'connected' after TCP crash"


def test_stop_then_start_does_not_raise_eaddrinuse():
    """Fix #1+#2: stop() must join thread so port is freed before start() re-binds."""
    import asyncio
    from unittest.mock import patch
    rt = _make_runtime()

    started = threading.Event()

    async def fake_run_servers(self_rt):
        started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            pass

    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"), \
         patch.object(rt, "_run_servers", fake_run_servers.__get__(rt)):
        rt.start(FlintContext(hal=get_hal()))
        started.wait(timeout=2.0)
        rt.stop()

    # After stop(), _thread must have joined (or be None) — re-entry guard must work
    assert not (rt._thread is not None and rt._thread.is_alive()), \
        "Thread is still alive after stop(); start() would race for the port"


def test_start_does_not_set_running_before_thread_alive():
    """Fix #1: _running=True must only be set once the worker is actually alive.
    If stop() is called before the loop is created, it must still terminate the thread."""
    from unittest.mock import patch
    rt = _make_runtime()

    ready = threading.Event()
    block = threading.Event()

    async def slow_run_servers(self_rt):
        ready.set()
        block.wait(timeout=5)

    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"), \
         patch.object(rt, "_run_servers", slow_run_servers.__get__(rt)):
        rt.start(FlintContext(hal=get_hal()))
        ready.wait(timeout=2.0)
        # stop() before the servers are actually serving
        rt.stop()
        block.set()
        if rt._thread is not None:
            rt._thread.join(timeout=3.0)

    assert not (rt._thread is not None and rt._thread.is_alive()), \
        "Thread still alive after stop() called before loop was ready"
    assert rt._running is False


def test_run_tcp_sets_status_error_not_connected_on_exception():
    """Fix #7 variant: _status exposed via property reflects crash."""
    from unittest.mock import patch
    rt = _make_runtime()
    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"):
        with patch("flint.gotchi.protocol.run_server", side_effect=OSError("bind failed")):
            rt._running = True
            rt._status = "connected"
            rt._run_tcp()
    assert rt.status in ("error", "stopped", "idle"), \
        f"_status was '{rt.status}' after crash — expected 'error', 'stopped', or 'idle'"


def test_approval_pending_auto_clears_after_timeout():
    """Paliativo bug3: quando CC resolve a permissão no terminal, o hook fica bloqueado
    no socket e _approval_pending nunca limpa via disconnect. on_approval_request deve
    registrar o timestamp; on_approval_request chamado de novo (ou tick de render) deve
    limpar automaticamente se passaram mais de N segundos sem resposta do gotchi."""
    import time
    rt = _make_runtime()
    rt._approval_started_at = 0.0

    rt.on_approval_request("Edit: main.py")
    assert rt._approval_pending is True

    # Simular que o CC já resolveu há 61s (timeout=60s)
    rt._approval_started_at = time.monotonic() - 61.0

    rt.tick_approval_timeout()

    assert rt._approval_pending is False, (
        "approval_pending deve limpar automaticamente após timeout "
        "para o caso em que o CC resolveu no terminal e o socket nunca fechou"
    )


def test_approval_pending_not_cleared_before_timeout():
    """O timeout não deve disparar cedo — dentro de 10s ainda deve mostrar o overlay."""
    import time
    rt = _make_runtime()
    rt._approval_started_at = 0.0

    rt.on_approval_request("Bash: rm -rf")
    rt._approval_started_at = time.monotonic() - 5.0  # apenas 5s

    rt.tick_approval_timeout()

    assert rt._approval_pending is True, "aprovação não deve limpar antes dos 60s de timeout"


def test_load_stats_not_called_in_start_directly(ctx):
    """Fix #4: load_stats must not block in start() — it must be deferred to the worker."""
    import asyncio
    from unittest.mock import patch
    rt = _make_runtime()
    load_stats_called_from = []

    def fake_load_stats(hal, ctx_arg):
        import traceback
        stack = "".join(traceback.format_stack())
        load_stats_called_from.append(stack)
        from flint.gotchi.stats import GotchiStats
        return GotchiStats()

    with patch("flint.gotchi.runtime.load_stats", side_effect=fake_load_stats), \
         patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"), \
         patch.object(rt, "_run_servers", lambda: asyncio.sleep(0)):
        rt.start(ctx)
        # Give thread a moment to run
        if rt._thread is not None:
            rt._thread.join(timeout=1.0)

    for stack in load_stats_called_from:
        assert "start" not in stack.split("_run_tcp")[0] or "_run_tcp" in stack, \
            "load_stats() was called from start() on the main thread (must be deferred to worker)"
