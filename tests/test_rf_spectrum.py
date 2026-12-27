import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ, ISM_FREQUENCIES_HIGH_MHZ
from pixie.keys import KEY3


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.rf.rf_spectrum import RfSpectrumTool
    return RfSpectrumTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("rf_spectrum")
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


def test_on_key_back_stops_and_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_on_key_ok_lock_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_worker_sweeps_the_full_ism_table(tool, ctx):
    """The live spectrum must sample every curated frequency, not stop at
    the first one — this is the same table rf_scan.py sweeps, rendered
    continuously instead of stopping at the first hit."""
    tool.init(ctx)
    # Let the worker complete at least one full sweep of the table.
    deadline = time.time() + 2.0
    while time.time() < deadline and any(v is None for v in tool._rssi_by_freq):
        time.sleep(0.02)
    tool.deinit(ctx)

    assert len(tool._rssi_by_freq) == len(ISM_FREQUENCIES_MHZ)
    assert all(v is not None for v in tool._rssi_by_freq)

    peak_idx = ISM_FREQUENCIES_MHZ.index(433.920)
    off_idx = ISM_FREQUENCIES_MHZ.index(315.000)
    assert tool._rssi_by_freq[peak_idx] > tool._rssi_by_freq[off_idx]


def test_defaults_to_low_band(tool):
    assert tool._band == 0
    assert tool._active_table() == ISM_FREQUENCIES_MHZ


def test_toggle_band_switches_table_and_resets_sweep(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)  # let the worker populate some rssi values
    assert any(v is not None for v in tool._rssi_by_freq)

    tool._toggle_band()

    assert tool._band == 1
    assert tool._active_table() == ISM_FREQUENCIES_HIGH_MHZ
    assert all(v is None for v in tool._rssi_by_freq)
    assert len(tool._rssi_by_freq) == len(ISM_FREQUENCIES_HIGH_MHZ)
    assert tool._peak_idx is None
    assert tool._peak_rssi is None
    tool.deinit(ctx)


def test_toggle_band_twice_returns_to_low_band(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    tool._toggle_band()
    assert tool._band == 0
    assert tool._active_table() == ISM_FREQUENCIES_MHZ
    tool.deinit(ctx)


def test_worker_sweeps_the_full_high_band_table_after_toggle(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    deadline = time.time() + 2.0
    while time.time() < deadline and any(v is None for v in tool._rssi_by_freq):
        time.sleep(0.02)
    tool.deinit(ctx)
    assert all(v is not None for v in tool._rssi_by_freq)


def test_render_does_not_raise_on_high_band(tool, ctx):
    tool.init(ctx)
    tool._toggle_band()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_axis_labels_differ_by_band(tool):
    low_labels = tool._axis_labels()
    tool._band = 1
    high_labels = tool._axis_labels()
    assert low_labels != high_labels
    assert len(high_labels) > 0


def test_key3_toggles_band(tool, ctx):
    tool.init(ctx)
    assert tool._band == 0
    tool.on_key(ctx, KEY3)
    assert tool._band == 1
    tool.on_key(ctx, KEY3)
    assert tool._band == 0
    tool.deinit(ctx)


def test_key3_does_nothing_while_locked(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool.on_key(ctx, "OK")  # Lock
    assert tool._locked
    tool.on_key(ctx, KEY3)
    assert tool._band == 0  # unchanged — band switch only applies while sweeping
    tool.deinit(ctx)


def test_worker_survives_band_toggle_mid_sweep(tool):
    """A band toggle while a pass is in flight must not crash the worker.

    Starting on the high band (53 entries) and switching back to the low
    band (46 entries) mid-pass used to make the stale pass write index 46+
    into the shorter list, raising IndexError."""

    probes: list[float] = []

    class _StubHAL:
        def rf_capabilities(self):
            return {"has_cc1101": True, "has_sdr": False}

        def rf_rssi_at(self, freq_mhz: float) -> float:
            probes.append(freq_mhz)
            if len(probes) == 3:
                tool._toggle_band()  # KEY3 arrives mid-pass: back to low band
            return -60.0

    class _StubCtx:
        hal = _StubHAL()

    tool._toggle_band()  # start on the high band (53 entries)
    assert len(tool._rssi_by_freq) == len(ISM_FREQUENCIES_HIGH_MHZ)

    tool._ctx = _StubCtx()
    tool._running = True
    tool._locked = False

    tool._sweep_once()  # must not raise

    assert tool._band == 0
    assert len(tool._rssi_by_freq) == len(ISM_FREQUENCIES_MHZ)
    assert all(v is None for v in tool._rssi_by_freq)
    assert tool._peak_idx is None
    assert tool._peak_rssi is None


def test_lock_refines_toward_the_strongest_frequency(tool):
    """OK ('Lock') stops the live sweep and does a fine pass around the
    current peak, mirroring Momentum's coarse->fine refinement (#116)."""

    class _StubHAL:
        def rf_capabilities(self):
            return {"has_cc1101": True, "has_sdr": False}

        def rf_rssi_at(self, freq_mhz: float) -> float:
            # Sharp true peak at 434.075 MHz — off the coarse grid's exact
            # entry, so the fine pass must actually narrow toward it.
            return -40.0 - abs(freq_mhz - 434.075) * 500.0

    class _StubCtx:
        hal = _StubHAL()

    tool._ctx = _StubCtx()
    tool._running = True
    tool._locked = False

    tool._sweep_once()
    tool._lock()

    assert tool._locked
    assert tool._locked_freq is not None
    assert tool._locked_freq == pytest.approx(434.075, abs=0.02)
