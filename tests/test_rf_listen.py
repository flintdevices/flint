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
    from tools.rf.rf_listen import RfListenTool
    return RfListenTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_listen")
    assert tool is not None
    assert tool.name
    assert tool.category == "RF"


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


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_left_right_tune_frequency_when_idle(tool, ctx):
    tool.init(ctx)
    start_freq = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz > start_freq
    tool.on_key(ctx, "LEFT")
    tool.on_key(ctx, "LEFT")
    assert tool._freq_mhz < start_freq
    tool.deinit(ctx)


def test_tuning_ignored_while_listening(tool, ctx):
    tool.init(ctx)
    tool._listening = True
    freq = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == freq
    tool.deinit(ctx)


def test_ok_starts_listening_and_captures_signal(tool, ctx):
    tool.init(ctx)
    tool._freq_mhz = 433.92  # matches MockRfHAL's signal frequency
    tool.on_key(ctx, "OK")
    deadline = time.time() + 2.0
    while time.time() < deadline and tool._signal is None and tool._error is None:
        time.sleep(0.02)
    assert tool._signal is not None
    assert tool._signal["freq_hz"] == 433920000
    tool.deinit(ctx)


def test_ok_replays_captured_signal(tool):
    calls = []

    class _StubHAL:
        def rf_capabilities(self):
            return {"has_cc1101": True, "has_sdr": False}

        def rf_receive(self, freq_mhz, timeout_s=10.0):
            return None

        def rf_transmit(self, signal, freq_mhz):
            calls.append((dict(signal), freq_mhz))

    class _StubCtx:
        hal = _StubHAL()

    tool._ctx = _StubCtx()
    tool._signal = {
        "freq_hz": 433920000, "protocol": "RcSwitch", "preset": "1",
        "key": 0xA1B2C3, "bit_len": 24, "te": 350, "data": "350 -1050",
        "manufacturer": "Unknown",
    }
    tool._listening = False
    tool.on_key(tool._ctx, "OK")
    time.sleep(0.05)

    assert len(calls) == 1
    assert calls[0][0]["key"] == 0xA1B2C3


def test_worker_decodes_princeton_protocol_from_a_raw_capture(tool):
    from tools.rf.protocols import encode_princeton

    class _StubHAL:
        def rf_capabilities(self):
            return {"has_cc1101": True, "has_sdr": False}

        def rf_receive(self, freq_mhz, timeout_s=10.0):
            return {
                "freq_hz": int(freq_mhz * 1_000_000), "protocol": "RAW",
                "preset": "FuriHalSubGhzPresetOok270Async", "key": 0,
                "bit_len": 100, "te": 270,
                "data": encode_princeton(0x005628A2, te=598),
                "manufacturer": "Unknown",
            }

    class _StubCtx:
        hal = _StubHAL()

    tool._ctx = _StubCtx()
    tool._stop.clear()
    tool._worker()

    assert tool._signal is not None
    assert tool._signal["protocol"] == "Princeton (EV1527)"
    assert tool._signal["key"] == 0x005628A2


def test_tab_clears_signal_and_relistens(tool, ctx):
    tool.init(ctx)
    tool._signal = {"freq_hz": 433920000, "protocol": "RAW", "preset": "0",
                     "key": 0, "bit_len": 4, "te": 0, "data": "", "manufacturer": "Unknown"}
    tool.on_key(ctx, "TAB")
    assert tool._signal is None
    tool.deinit(ctx)


def test_back_from_capture_returns_to_tune_not_exit(tool, ctx):
    tool.init(ctx)
    tool._signal = {"freq_hz": 433920000, "protocol": "RAW", "preset": "0",
                    "key": 0, "bit_len": 4, "te": 0, "data": "", "manufacturer": "Unknown"}
    assert tool.on_key(ctx, "BACK") is None
    assert tool._signal is None
    assert tool.on_key(ctx, "BACK") == "BACK"       # tune screen still exits
    tool.deinit(ctx)


def test_back_from_error_returns_to_tune_not_exit(tool, ctx):
    tool.init(ctx)
    tool._error = "No signal"
    assert tool.on_key(ctx, "BACK") is None
    assert tool._error is None
    tool.deinit(ctx)


def test_back_while_listening_stops_without_exit_and_old_worker_cannot_leak(tool, ctx):
    tool.init(ctx)
    old_stop = tool._stop
    tool._listening = True
    assert tool.on_key(ctx, "BACK") is None
    assert tool._listening is False and old_stop.is_set()
    tool.deinit(ctx)
