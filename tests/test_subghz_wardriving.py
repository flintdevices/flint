import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.rf.protocols import encode_princeton


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.rf.subghz_wardriving import SubghzWardrivingTool
    return SubghzWardrivingTool()


_UNSET = object()
_DEFAULT_GPS_FIX = {
    "lat": -23.5505, "lon": -46.6333, "alt_m": 760.0,
    "satellites": 8, "hdop": 1.1, "speed_kmh": 12.0,
}


class _StubHAL:
    """Combines an RF hit with a GPS fix, like driving past an active
    garage remote — exercises both HAL primitives #118 wires together."""

    def __init__(self, freq_mhz=434.075, gps_fix=_UNSET, storage=None):
        self._freq_mhz = freq_mhz
        self._gps_fix = _DEFAULT_GPS_FIX if gps_fix is _UNSET else gps_fix
        self._storage = storage if storage is not None else {}
        self.storage_writes = []

    def rf_capabilities(self):
        return {"has_cc1101": True, "has_sdr": False}

    def rf_scan_freq(self, freq_mhz, timeout_s=5.0):
        return self._freq_mhz if abs(freq_mhz - self._freq_mhz) < 0.001 else None

    def rf_receive(self, freq_mhz, timeout_s=10.0):
        return {
            "freq_hz": int(freq_mhz * 1_000_000), "protocol": "RAW",
            "preset": "0", "key": 0, "bit_len": 100, "te": 270,
            "data": encode_princeton(0x005628A2, te=598),
            "manufacturer": "Unknown",
        }

    def gps_read(self, timeout_s=5.0):
        return self._gps_fix

    def storage_get(self, ctx, tool_id, key):
        return self._storage.get(key)

    def storage_set(self, ctx, tool_id, key, value):
        self._storage[key] = value
        self.storage_writes.append((key, value))

    def sound_beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        self.beeps = getattr(self, "beeps", 0) + 1


class _StubCtx:
    def __init__(self, hal):
        self.hal = hal


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("subghz_wardriving")
    assert tool is not None
    assert tool.name
    assert tool.category == "RF"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise_with_empty_log(tool, ctx):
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


def test_capture_once_logs_signal_with_gps_fix_and_decodes_protocol(tool):
    hal = _StubHAL()
    tool._ctx = _StubCtx(hal)
    tool._stop.clear()

    captured = tool._capture_once()

    assert captured is True
    assert len(tool._log) == 1
    entry = tool._log[0]
    assert entry["protocol"] == "Princeton (EV1527)"
    assert entry["key"] == 0x005628A2
    assert entry["lat"] == pytest.approx(-23.5505)
    assert entry["lon"] == pytest.approx(-46.6333)
    assert hal.beeps == 1


def test_capture_once_persists_the_log_via_storage(tool):
    hal = _StubHAL()
    tool._ctx = _StubCtx(hal)
    tool._stop.clear()

    tool._capture_once()

    assert len(hal.storage_writes) == 1
    key, value = hal.storage_writes[0]
    saved = json.loads(value)
    assert len(saved) == 1
    assert saved[0]["key"] == 0x005628A2


def test_capture_once_records_no_fix_when_gps_unavailable(tool):
    hal = _StubHAL(gps_fix=None)
    tool._ctx = _StubCtx(hal)
    tool._stop.clear()

    tool._capture_once()

    assert tool._log[0]["lat"] is None
    assert tool._log[0]["lon"] is None


def test_capture_once_dedups_the_same_signal_within_the_cooldown_window(tool):
    """A remote that keeps repeating its transmission (or persistent RF
    noise) must not flood the log with duplicate entries every sweep."""
    hal = _StubHAL()
    tool._ctx = _StubCtx(hal)
    tool._stop.clear()

    tool._capture_once()
    tool._capture_once()
    tool._capture_once()

    assert len(tool._log) == 1
    assert hal.beeps == 1   # no beep for the deduped repeats


def test_capture_once_returns_false_when_nothing_on_the_air():
    class _QuietHAL(_StubHAL):
        def rf_scan_freq(self, freq_mhz, timeout_s=5.0):
            return None

    tool_hal = _QuietHAL()

    from tools.rf.subghz_wardriving import SubghzWardrivingTool
    tool = SubghzWardrivingTool()
    tool._ctx = _StubCtx(tool_hal)
    tool._stop.clear()

    assert tool._capture_once() is False
    assert tool._log == []


def test_load_log_preloads_existing_entries_from_storage(tool):
    """Unit-tests the loader directly (not through init(), which also starts
    the capture worker — with an instant-resolving stub HAL that races the
    assertion instead of the real HAL's genuine I/O latency)."""
    existing = json.dumps([{"freq_hz": 433920000, "protocol": "RAW", "key": 0,
                             "lat": 1.0, "lon": 2.0, "ts": 0}])
    hal = _StubHAL(storage={"log": existing})
    tool._ctx = _StubCtx(hal)

    loaded = tool._load_log()

    assert len(loaded) == 1
    assert loaded[0]["freq_hz"] == 433920000
