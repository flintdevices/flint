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
    return rt


def test_singleton_exists():
    from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
    assert CLAUDEGOTCHI_RUNTIME is not None


def test_should_autostart_returns_false(ctx):
    rt = _make_runtime()
    assert rt.should_autostart(ctx) is False


def test_on_tool_event_increments_counter():
    rt = _make_runtime()
    rt.on_tool_event("Bash")
    assert rt._session_tool_calls == 1
    assert rt._last_tool == "Bash"
    assert rt._status == "thinking"


def test_on_tool_event_multiple():
    rt = _make_runtime()
    rt.on_tool_event("Read")
    rt.on_tool_event("Write")
    rt.on_tool_event("Bash")
    assert rt._session_tool_calls == 3


def test_on_session_end_resets_counter():
    rt = _make_runtime()
    rt.on_tool_event("Bash")
    rt.on_tool_event("Bash")
    rt.on_session_end()
    assert rt._session_tool_calls == 0
    assert rt._status == "idle"


def test_on_session_end_accumulates_lifetime_tool_calls():
    rt = _make_runtime()
    rt._stats = GotchiStats(lifetime_tool_calls=50)
    rt.on_tool_event("Bash")
    rt.on_tool_event("Read")
    rt.on_session_end()
    assert rt._stats.lifetime_tool_calls == 52


def test_status_property():
    rt = _make_runtime()
    assert rt.status == "idle"
    rt.on_tool_event("Bash")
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

    # Patch _add_icon/_remove_icon to be no-ops
    with patch.object(rt, "_add_icon"), patch.object(rt, "_remove_icon"):
        # Patch run_server to raise immediately
        with patch("flint.gotchi.runtime.run_server", side_effect=OSError("port in use")):
            rt._running = True
            rt._run_tcp()  # runs synchronously in this thread

    assert rt._running is False, "_running must be reset to False when TCP thread crashes"
    assert "port in use" in (rt._error or ""), "_error must record the exception"
