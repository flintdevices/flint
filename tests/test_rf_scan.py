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
    from tools.rf.rf_scan import RfScanTool
    return RfScanTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_scan")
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
    time.sleep(0.05)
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
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_tab_does_not_start_scan(tool, ctx):
    """ADR-0022: TAB is not an action key; Re-scan is slot 2 on the capture screen."""
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    assert not tool._scanning
    tool.deinit(ctx)


def test_on_key_key1_starts_scan(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")
    time.sleep(0.05)
    tool.deinit(ctx)


def test_on_key_ok_replay_does_not_raise_when_no_signal(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_scan_beeps_once_a_signal_is_captured(tool, ctx, monkeypatch):
    beeps = []
    monkeypatch.setattr(ctx.hal, "sound_beep", lambda **kw: beeps.append(kw))
    tool.init(ctx)
    tool.on_key(ctx, "OK")

    def _got_signal():
        return tool._signal is not None

    end = time.time() + 2.0
    while not _got_signal() and time.time() < end:
        time.sleep(0.01)
    tool.deinit(ctx)

    assert _got_signal()
    assert len(beeps) == 1


def test_render_after_signal_captured_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    # Inject a mock captured signal directly
    tool._signal = {
        "freq_hz": 433920000,
        "protocol": "RcSwitch",
        "preset": "1",
        "key": 0xA1B2C3,
        "bit_len": 24,
        "te": 350,
        "data": "350 -1050 350 -1050",
        "manufacturer": "Unknown",
    }
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_error_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._error = "No RF hardware"
    tool._scanning = False
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    tool._scanning = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool._scanning = False
    tool.deinit(ctx)


def test_cli_run_reports_signal_in_result(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["signal"] is not None
    assert result["data"]["signal"]["freq_hz"] == 433920000
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Frequency sweep (regression: signal at a neighboring ISM point was missed
# because the tool only ever probed a single fixed frequency, 433.92 MHz)
# ---------------------------------------------------------------------------

class _FixedFreqStubHAL:
    """Only 'sees' a signal at one specific frequency — unlike MockRfHAL,
    it does not shortcut to always finding something at the default probe
    frequency, so it proves the tool actually sweeps rather than checking
    one point."""

    def __init__(self, signal_freq_mhz: float) -> None:
        self._signal_freq_mhz = signal_freq_mhz

    def rf_capabilities(self) -> dict:
        return {"has_cc1101": True, "has_sdr": False}

    def rf_scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        return freq_mhz if abs(freq_mhz - self._signal_freq_mhz) < 0.001 else None

    def rf_receive(self, freq_mhz: float, timeout_s: float = 10.0) -> "dict | None":
        return {
            "freq_hz": int(freq_mhz * 1_000_000),
            "protocol": "RcSwitch",
            "preset": "23",
            "key": 0x005628A2,
            "bit_len": 24,
            "te": 598,
            "data": "",
            "manufacturer": "Unknown",
        }

    def sound_beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        pass


class _StubCtx:
    def __init__(self, hal) -> None:
        self.hal = hal


def test_worker_decodes_princeton_protocol_from_a_raw_capture(tool):
    """hal.rf_receive() only ever returns RAW timings (see RealRfHAL.receive)
    — the tool must run the captured data through try_decode() so a real
    Princeton/EV1527 remote (like the one in the bug report) shows up
    decoded instead of as an opaque RAW dump."""
    from tools.rf.protocols import encode_princeton

    class _RawCaptureStubHAL:
        def rf_capabilities(self):
            return {"has_cc1101": True, "has_sdr": False}

        def rf_scan_freq(self, freq_mhz, timeout_s=5.0):
            return freq_mhz

        def rf_receive(self, freq_mhz, timeout_s=10.0):
            return {
                "freq_hz": int(freq_mhz * 1_000_000),
                "protocol": "RAW",
                "preset": "FuriHalSubGhzPresetOok270Async",
                "key": 0,
                "bit_len": 100,
                "te": 270,
                "data": encode_princeton(0x005628A2, te=598),
                "manufacturer": "Unknown",
            }

        def sound_beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
            pass

    tool._ctx = _StubCtx(_RawCaptureStubHAL())
    tool._stop.clear()

    tool._worker()

    assert tool._signal is not None
    assert tool._signal["protocol"] == "Princeton (EV1527)"
    assert tool._signal["key"] == 0x005628A2


def test_worker_finds_signal_off_the_default_probe_frequency(tool):
    """Reproduces the CardputerZero + Flipper Zero bug report: a real signal
    at 434.075 MHz (a neighboring curated ISM point) must still be found
    even though the tool's default probe frequency is 433.92 MHz."""
    tool._ctx = _StubCtx(_FixedFreqStubHAL(434.075))
    tool._stop.clear()

    tool._worker()

    assert tool._error is None
    assert tool._signal is not None
    assert tool._freq_mhz == pytest.approx(434.075)


def test_back_from_capture_error_and_scanning_stays_in_tool(tool, ctx):
    tool.init(ctx)
    tool._signal = {"freq_hz": 433920000, "protocol": "RAW", "preset": "0",
                    "key": 0, "bit_len": 4, "te": 0, "data": "", "manufacturer": "Unknown"}
    assert tool.on_key(ctx, "BACK") is None and tool._signal is None
    tool._error = "No signal found"
    assert tool.on_key(ctx, "BACK") is None and tool._error is None
    tool._scanning = True
    assert tool.on_key(ctx, "BACK") is None and tool._scanning is False
    assert tool.on_key(ctx, "BACK") == "BACK"       # start screen exits
    tool.deinit(ctx)
