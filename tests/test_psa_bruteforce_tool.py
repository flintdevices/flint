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
    from tools.rf.psa_bruteforce import PsaBruteforceTool
    return PsaBruteforceTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("psa_bruteforce")
    assert tool is not None
    assert tool.name
    assert tool.category == "RF"
    assert tool.help_text


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_starts_in_params_state_and_is_text_editing_delegates(tool, ctx):
    tool.init(ctx)
    assert tool._state == "PARAMS"
    assert tool.is_text_editing(ctx) is False
    tool.deinit(ctx)


def test_back_from_params_exits_tool(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_run_transitions_to_running_then_result_on_found(tool, ctx, monkeypatch):
    def fake_run(key1, key2, *, cancel, on_progress=None, **_kwargs):
        if on_progress is not None:
            on_progress(10, 100)
        return {
            "status": __import__("tools.rf.psa_bruteforce_engine", fromlist=["STATUS_FOUND"]).STATUS_FOUND,
            "decrypted_serial": 0x1234,
            "decrypted_counter": 0x5678,
            "decrypted_button": 0x1,
            "decrypted_crc": 0xAB,
            "progress_current": 100,
            "progress_total": 100,
        }

    monkeypatch.setattr("tools.rf.psa_bruteforce.run", fake_run)

    tool.init(ctx)
    tool.on_key(ctx, "KEY1")  # submits the form (ADR-0022: key 4 submits any field)
    assert tool._worker is not None

    tool._worker.join(timeout=2)
    assert tool._state == "RESULT"

    from tools.rf.psa_bruteforce_engine import STATUS_FOUND
    assert tool._result["status"] == STATUS_FOUND

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise on the RESULT/FOUND path

    tool.deinit(ctx)


def test_cancel_sets_event_during_running(tool, ctx, monkeypatch):
    import threading

    started = threading.Event()
    released = threading.Event()

    def fake_run(key1, key2, *, cancel, on_progress=None, **_kwargs):
        started.set()
        released.wait(timeout=2)
        from tools.rf.psa_bruteforce_engine import STATUS_CANCELLED
        return {"status": STATUS_CANCELLED, "progress_current": 0, "progress_total": 1}

    monkeypatch.setattr("tools.rf.psa_bruteforce.run", fake_run)

    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    assert started.wait(timeout=2)

    tool.on_key(ctx, "BACK")
    assert tool._cancel.is_set()
    released.set()

    tool._worker.join(timeout=2)
    tool.deinit(ctx)


def test_result_new_search_returns_to_params(tool, ctx, monkeypatch):
    from tools.rf.psa_bruteforce_engine import STATUS_NOT_FOUND

    def fake_run(key1, key2, *, cancel, on_progress=None, **_kwargs):
        return {"status": STATUS_NOT_FOUND, "progress_current": 1, "progress_total": 1}

    monkeypatch.setattr("tools.rf.psa_bruteforce.run", fake_run)

    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    tool._worker.join(timeout=2)
    assert tool._state == "RESULT"

    tool.on_key(ctx, "OK")
    assert tool._state == "PARAMS"
    tool.deinit(ctx)
