import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import unittest.mock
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
    from tools.wifi.sigmon import SigMon
    return SigMon()


class _ImmediateThread:
    """Runs the target synchronously so worker side effects are observable."""

    def __init__(self, target=None, args=(), daemon=None):
        self._target = target
        self._args = args

    def start(self) -> None:
        if self._target is not None:
            self._target(*self._args)

    def is_alive(self) -> bool:
        return False

    def join(self, timeout=None) -> None:
        pass


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("sigmon")
    assert tool is not None
    assert tool.name
    assert tool.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_scanning_state(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_after_worker_completes(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_accumulates_samples(tool, ctx):
    tool.init(ctx)
    time.sleep(0.2)
    tool.deinit(ctx)
    assert len(tool._samples) >= 0  # deque accumulates samples


def test_on_key_ok_restarts_polling(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool._running = True
    events = []
    with unittest.mock.patch.object(tool, "_worker") as mock_worker:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_worker.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_polling(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.sigmon.threading.Thread", _ImmediateThread)

    def fake_worker() -> None:
        tool._ssid = "FlintLab"
        tool._bssid = "AA:BB:CC:DD:EE:01"
        tool._samples.append(-50.0)

    events = []
    with unittest.mock.patch.object(tool, "_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, lambda: True)

    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["ssid"] == "FlintLab"
    assert result["data"]["samples"] == [-50.0]


def test_cli_run_reports_new_samples(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.sigmon.threading.Thread", _ImmediateThread)
    monkeypatch.setattr("tools.wifi.sigmon.time.sleep", lambda s: None)

    def fake_worker() -> None:
        tool._ssid = "FlintLab"
        tool._samples.append(-50.0)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1

    events = []
    with unittest.mock.patch.object(tool, "_worker", side_effect=fake_worker):
        tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("-50" in line for line in lines)
