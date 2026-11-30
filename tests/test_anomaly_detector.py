import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image

from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.net.anomaly_detector import AnomalyDetectorTool
    return AnomalyDetectorTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("anomaly_detector")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_all_views(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    for _ in range(3):
        tool.render(draw, img)
        tool.on_key(ctx, "RIGHT")
    tool.deinit(ctx)


def test_on_key_ok_toggles_monitoring(tool, ctx, monkeypatch):
    import socket as socket_mod
    import threading as th

    barrier = th.Event()

    def blocking_socket(*a, **kw):
        barrier.wait(timeout=2)
        raise OSError("unblocked in test")

    monkeypatch.setattr(socket_mod, "socket", blocking_socket)

    tool.init(ctx)
    assert not tool._monitoring
    tool.on_key(ctx, "OK")
    assert tool._monitoring    # True: workers started, socket not yet attempted
    tool.on_key(ctx, "OK")
    assert not tool._monitoring  # False: stop requested
    barrier.set()              # unblock workers so they can exit cleanly
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_clear_slot_clears_alerts(tool, ctx):
    tool.init(ctx)
    tool._alerts.append({"time": "12:00:00", "score": "-0.1", "pps": "10",
                          "avg_size": "64", "syn_ratio": "0.1", "ports": "5"})
    tool._stats["anomalies"] = 1
    assert [label for label, _ in tool._slot_actions()] == ["Start", "Clear"]
    tool.on_key(ctx, "KEY2")    # not monitoring: slot 2 = Clear
    assert len(tool._alerts) == 0
    assert tool._stats["anomalies"] == 0
    tool.deinit(ctx)


def test_on_key_left_right_switches_view(tool, ctx):
    tool.init(ctx)
    initial = tool._view_idx
    tool.on_key(ctx, "RIGHT")
    assert tool._view_idx == (initial + 1) % 3
    tool.on_key(ctx, "LEFT")
    assert tool._view_idx == initial
    tool.deinit(ctx)


def test_on_key_up_down_scrolls_alerts(tool, ctx):
    tool.init(ctx)
    tool._view_idx = 1  # Alerts view
    tool.on_key(ctx, "DOWN")
    assert tool._scroll == 1
    tool.on_key(ctx, "UP")
    assert tool._scroll == 0
    tool.deinit(ctx)


def test_traffic_features_get_features_empty():
    from tools.net.anomaly_detector import TrafficFeatures
    tf = TrafficFeatures()
    assert tf.get_features() is None


def test_traffic_features_get_features_with_data():
    from tools.net.anomaly_detector import TrafficFeatures
    tf = TrafficFeatures()
    for _ in range(10):
        tf.add_packet(64, 6, 12345, 443, 0x02)
    result = tf.get_features()
    assert result is not None
    assert len(result) == 11
    assert all(isinstance(v, float) for v in result)


# ── BUG 1: duplicate workers on rapid OK toggle ──────────────────────────────

def test_ok_start_blocked_when_workers_already_alive(tool, ctx):
    """Workers must not be duplicated when _sniff_running=True."""
    tool.init(ctx)
    tool._sniff_running = True  # simulate previous workers still alive
    tool.on_key(ctx, "OK")      # attempt to start - must be a no-op
    assert not tool._monitoring, "_monitoring must stay False while old workers are running"
    tool._sniff_running = False
    tool.deinit(ctx)


# ── BUG 2: socket failure leaves _monitoring=True ────────────────────────────

def test_monitoring_cleared_on_socket_failure(tool, ctx, monkeypatch):
    """_sniff_worker must clear _monitoring when socket creation fails."""
    import socket as socket_mod
    monkeypatch.setattr(socket_mod, "socket", lambda *a, **kw: (_ for _ in ()).throw(PermissionError("no cap")))
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.1)  # give sniff_worker time to fail and clear the flag
    assert not tool._monitoring, "_monitoring must be False after socket failure"
    tool.deinit(ctx)


# ── BUG 3: _scroll not reset on alert clear ──────────────────────────────────

def test_scroll_reset_when_alerts_cleared(tool, ctx):
    """The Clear slot must reset _scroll to 0."""
    tool.init(ctx)
    tool._view_idx = 1   # Alerts view
    tool._scroll = 15    # simulate user has scrolled down
    tool._alerts.append({"time": "12:00", "score": "-0.1", "pps": "5",
                          "avg_size": "64", "syn_ratio": "0.0", "ports": "2"})
    tool.on_key(ctx, "KEY2")
    assert tool._scroll == 0, "_scroll must be reset to 0 when alerts are cleared"
    tool.deinit(ctx)


# ── GAP 8: training failure not surfaced ─────────────────────────────────────

def test_train_error_set_when_samples_insufficient(tool, ctx):
    """_train_error must describe the failure when fewer than 10 samples exist."""
    tool.init(ctx)
    tool._training = True
    tool._train_worker()  # no packets → 0 samples < 10
    assert tool._train_error, "_train_error must be set when training fails due to insufficient samples"
    tool.deinit(ctx)


# ── GAP 9: state not reset on restart ────────────────────────────────────────

def test_stats_and_features_reset_on_restart(tool, ctx):
    """Restarting monitoring must zero anomalies, last_score, and the feature deque."""
    tool.init(ctx)
    # accumulate stale state
    tool._stats["anomalies"] = 7
    tool._stats["last_score"] = -0.9
    tool._stats["packets"] = 200
    for _ in range(10):
        tool._features.add_packet(64, 6, 1234, 443, 0x02)

    tool.on_key(ctx, "OK")  # start fresh

    assert tool._stats["anomalies"] == 0, "anomalies must reset on restart"
    assert tool._stats["last_score"] == 0.0, "last_score must reset on restart"
    assert tool._stats["packets"] == 0, "packets must reset on restart"
    assert len(tool._features.packets) == 0, "feature deque must be cleared on restart"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    tool._monitoring = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool.deinit(ctx)


def test_cli_run_starts_workers(tool, ctx, monkeypatch):
    import threading as th

    started: list = []

    class FakeThread:
        def __init__(self, target=None, args=(), daemon=None, name=None, **kw):
            started.append(target)

        def start(self) -> None:
            pass

    monkeypatch.setattr(th, "Thread", FakeThread)

    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)

    assert tool._sniff_worker in started
    assert tool._detect_worker in started
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("monitoring started" in line for line in lines)
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_progress_and_final_stats(tool, ctx, monkeypatch):
    import threading as th

    class FakeThread:
        def __init__(self, target=None, args=(), daemon=None, name=None, **kw):
            self._target = target

        def start(self) -> None:
            if self._target == tool._sniff_worker:
                with tool._lock:
                    tool._stats["packets"] = 7

    monkeypatch.setattr(th, "Thread", FakeThread)
    monkeypatch.setattr("tools.net.anomaly_detector.time.sleep", lambda s: None)

    tool.init(ctx)
    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1  # let the loop run exactly once

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("packets=7" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["stats"]["packets"] == 7
    tool.deinit(ctx)


def test_slots_while_monitoring_are_stop_train_clear(tool, ctx):
    """ADR-0022: slot order follows the footer — Stop, Train, Clear."""
    tool.init(ctx)
    tool._monitoring = True
    assert [label for label, _ in tool._slot_actions()] == ["Stop", "Train", "Clear"]
    tool._alerts.append({"time": "12:00", "score": "-0.1", "pps": "5",
                          "avg_size": "64", "syn_ratio": "0.0", "ports": "2"})
    tool.on_key(ctx, "KEY3")
    assert len(tool._alerts) == 0
    tool._monitoring = False
    tool.deinit(ctx)
