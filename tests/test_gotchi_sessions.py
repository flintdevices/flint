import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

import time
import threading

from flint.gotchi.session import SessionInfo, infer_client
from flint.gotchi.stats import GotchiStats


# --- infer_client ---

def test_infer_claude_bash():
    assert infer_client("Bash") == "claude"

def test_infer_claude_read():
    assert infer_client("Read") == "claude"

def test_infer_opencode_shell():
    assert infer_client("shell") == "opencode"

def test_infer_unknown():
    assert infer_client("some_mystery_tool") == "unknown"


# --- SessionInfo ---

def test_session_elapsed_label_seconds():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 30
    assert s.elapsed_label() == "30s"

def test_session_elapsed_label_minutes():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 125
    assert s.elapsed_label() == "2m"

def test_session_elapsed_label_hours():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 3690
    assert s.elapsed_label() == "1h 1m"


# --- GotchiRuntime session tracking ---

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


def test_on_tool_event_creates_session():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 1
    s = sessions[0]
    assert s.id == "10.0.0.1:5000"
    assert s.client == "claude"
    assert s.tool_calls == 1
    assert s.last_tool == "Bash"
    assert s.status == "active"


def test_on_tool_event_increments_existing_session():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Read")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 1
    assert sessions[0].tool_calls == 2
    assert sessions[0].last_tool == "Read"


def test_two_concurrent_sessions():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.2:6000", "shell")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 2
    ids = {s.id for s in sessions}
    assert ids == {"10.0.0.1:5000", "10.0.0.2:6000"}


def test_on_session_end_marks_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    sessions = rt.sessions_snapshot()
    assert sessions[0].status == "ended"
    assert sessions[0].ended_at is not None


def test_tick_sessions_removes_old_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    # Backdate ended_at beyond TTL
    rt._sessions["10.0.0.1:5000"].ended_at = time.monotonic() - 601
    rt.tick_sessions()
    assert rt.sessions_snapshot() == []


def test_tick_sessions_keeps_recent_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    rt.tick_sessions()
    assert len(rt.sessions_snapshot()) == 1


def test_dismiss_session_removes_it():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.dismiss_session("10.0.0.1:5000")
    assert rt.sessions_snapshot() == []


def test_sessions_snapshot_returns_copy():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    snap1 = rt.sessions_snapshot()
    rt.on_tool_event("10.0.0.2:6000", "Read")
    snap2 = rt.sessions_snapshot()
    assert len(snap1) == 1
    assert len(snap2) == 2


def test_backward_compat_last_tool():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    assert rt.last_tool == "Bash"


def test_backward_compat_session_tool_calls():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Read")
    assert rt.session_tool_calls == 2
