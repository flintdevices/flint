"""Visual layer of the RF tools — widgets render and the screens show the right
guidance for each state. No hardware."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from pixie.render_target import MockRenderTarget
from pixie.widgets import (
    FreqDial, ProgressBar, PulseTrain, RadarPulse, SignalMeter, SpectrumBars,
    StepTracker, signal_quality,
)
from pixie.widgets.pulse_train import pulse_points
from pixie.tokens import BG_PRIMARY
from tools.rf import ism_frequencies as ism
from tools.rf._visuals import durations_of, protocol_label, signal_detail
from tools.rf.protocols import encode_princeton, try_decode


def _rt():
    rt = MockRenderTarget(320, 170)
    rt.rectangle([(0, 0), (320, 170)], fill=BG_PRIMARY)
    return rt


def _painted(rt, rect):
    """True if anything other than the background was drawn inside rect."""
    x, y, w, h = rect
    px = rt.image.load()
    return any(px[i, j] != BG_PRIMARY for i in range(x, x + w) for j in range(y, y + h))


# ------------------------------ widgets ------------------------------------

@pytest.mark.parametrize("dbm,label", [
    (None, "NO DATA"), (-108, "NONE"), (-90, "WEAK"), (-75, "FAIR"), (-50, "STRONG"),
])
def test_signal_quality_words(dbm, label):
    assert signal_quality(dbm)[0] == label


def test_signal_quality_fill_is_clamped():
    assert signal_quality(-200)[1] == 0.0
    assert signal_quality(0)[1] == 1.0


def test_signal_meter_draws_more_segments_for_stronger_signal():
    weak, strong = _rt(), _rt()
    SignalMeter(-100).render(weak, weak.image, (4, 4, 150, 24))
    SignalMeter(-45).render(strong, strong.image, (4, 4, 150, 24))
    idle = (BG_PRIMARY, (28, 29, 46), (37, 38, 56))

    def lit(rt):
        return sum(1 for i in range(4, 154) if rt.image.getpixel((i, 6)) not in idle)

    assert lit(strong) > lit(weak)


def test_pulse_points_long_gap_does_not_flatten_the_frame():
    durations = [350, -1050, 350, -1050, 350, -350 * 31]
    points, truncated = pulse_points(durations, 300)
    assert not truncated
    first_pulse_px = points[0][0]
    assert first_pulse_px >= 2  # the sync gap was capped, so pulses stay visible


def test_pulse_points_truncates_instead_of_squashing():
    durations = [300, -300] * 500
    points, truncated = pulse_points(durations, 100)
    assert truncated
    assert points[-1][0] <= 100


def test_pulse_points_empty():
    assert pulse_points([], 100) == ([], False)


def test_pulse_train_draws_inside_its_rect():
    rt = _rt()
    PulseTrain([300, -300] * 10).render(rt, rt.image, (10, 10, 100, 30))
    assert _painted(rt, (10, 10, 100, 30))
    assert not _painted(rt, (120, 0, 200, 170))


def test_progress_bar_fraction_is_clamped_and_fills():
    rt = _rt()
    ProgressBar(5.0).render(rt, rt.image, (0, 0, 100, 8))
    ProgressBar(-1.0).render(rt, rt.image, (0, 20, 100, 8))
    assert rt.image.getpixel((98, 4)) != rt.image.getpixel((98, 24))


def test_radar_pulse_animates_with_phase():
    a, b = _rt(), _rt()
    RadarPulse(0.1).render(a, a.image, (0, 0, 64, 64))
    RadarPulse(0.6).render(b, b.image, (0, 0, 64, 64))
    assert a.image.tobytes() != b.image.tobytes()


def test_step_tracker_marks_done_current_and_next_differently():
    rt = _rt()
    StepTracker(["A", "B", "C"], 1).render(rt, rt.image, (0, 0, 300, 30))
    xs = [50, 150, 250]
    colors = {rt.image.getpixel((x - 5, 7)) for x in xs}
    assert len(colors) >= 2


def test_freq_dial_and_spectrum_render():
    rt = _rt()
    FreqDial(433.92, 20.0, [433.92]).render(rt, rt.image, (4, 4, 312, 52))
    SpectrumBars([-100.0, None, -60.0], peak_idx=2, cursor_idx=1,
                 x_labels=[(0, "300"), (2, "440")]).render(rt, rt.image, (4, 60, 312, 100))
    assert _painted(rt, (4, 4, 312, 52)) and _painted(rt, (4, 60, 312, 100))


def test_widgets_tolerate_tiny_rects():
    rt = _rt()
    for w in (SignalMeter(-50), ProgressBar(0.5), RadarPulse(0.3), StepTracker(["a"], 0),
              PulseTrain([1, -1]), FreqDial(), SpectrumBars([1.0])):
        w.render(rt, rt.image, (0, 0, 2, 2))


# ------------------------------ helpers ------------------------------------

def test_describe_frequency_is_plain_language():
    assert "garage" in ism.describe_frequency(315.0)
    assert "emote" in ism.describe_frequency(433.92)
    assert ism.describe_frequency(600.0) == "Custom frequency"


def test_next_preset_wraps_both_ways():
    assert ism.next_preset(433.92, 1) == 868.35
    assert ism.next_preset(915.0, 1) == 315.0
    assert ism.next_preset(315.0, -1) == 915.0
    assert ism.next_preset(440.0, -1) == 433.92


def test_find_active_frequency_reports_probe_progress():
    class Hal:
        def rf_scan_freq(self, f, timeout_s=0.0):
            return None
    seen = []
    ism.find_active_frequency(Hal(), 433.92, threading.Event(),
                              on_probe=lambda f, i, n: seen.append((f, i, n)))
    assert seen[0][0] == 433.92 and seen[0][1] == 0
    total = seen[0][2]
    assert total == len(ism.ISM_FREQUENCIES_MHZ)  # last-seen freq is deduplicated from the table
    assert [i for _, i, _ in seen] == list(range(total))


def test_signal_summary_helpers():
    sig = try_decode({"freq_hz": 1, "protocol": "RAW", "key": 0, "te": 0,
                      "data": encode_princeton(0xABCDE1, 350)})
    assert protocol_label(sig).startswith("Princeton")
    assert "0xABCDE1" in signal_detail(sig)
    assert len(durations_of(sig)) == 50
    assert protocol_label({"protocol": "RAW"}) == "Unknown (raw)"
    assert durations_of({"data": "x y"}) == []


# ------------------------------ screens ------------------------------------

@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _render(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)
    return img


def _diff(a, b):
    return a.tobytes() != b.tobytes()


_SIG = try_decode({"freq_hz": 433_920_000, "protocol": "RAW", "key": 0, "bit_len": 0, "te": 0,
                   "data": encode_princeton(0xABCDE1, 350)})


@pytest.mark.parametrize("module,cls", [
    ("tools.rf.rf_listen", "RfListenTool"),
    ("tools.rf.rf_scan", "RfScanTool"),
])
def test_capture_screens_have_a_distinct_picture_per_state(ctx, module, cls):
    import importlib
    tool = getattr(importlib.import_module(module), cls)()
    tool.init(ctx)
    idle = _render(tool)

    busy_attr = "_listening" if cls == "RfListenTool" else "_scanning"
    setattr(tool, busy_attr, True)
    if hasattr(tool, "_listen_started"):
        tool._listen_started = time.monotonic()
    busy = _render(tool)
    setattr(tool, busy_attr, False)

    tool._signal = _SIG
    captured = _render(tool)
    tool._sent_at = time.monotonic()
    sent = _render(tool)
    tool._sent_at = None
    tool._signal = None
    tool._error = "No signal" if cls == "RfListenTool" else "No signal found"
    error = _render(tool)

    states = [idle, busy, captured, sent, error]
    for i, a in enumerate(states):
        for b in states[i + 1:]:
            assert _diff(a, b)


def test_listen_up_down_jumps_between_band_presets(ctx):
    from tools.rf.rf_listen import RfListenTool
    tool = RfListenTool()
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    assert tool._freq_mhz == 868.35
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    assert tool._freq_mhz == 315.0


def test_listen_replay_shows_sending_then_sent(ctx):
    from tools.rf.rf_listen import RfListenTool
    tool = RfListenTool()
    tool.init(ctx)
    tool._signal = _SIG
    tool.on_key(ctx, "OK")
    assert tool._sending is True
    deadline = time.time() + 2
    while tool._sending and time.time() < deadline:
        time.sleep(0.01)
    assert tool._sent_at is not None and not tool._sending


def test_listen_ignores_keys_that_would_interrupt_a_listen(ctx):
    from tools.rf.rf_listen import RfListenTool
    tool = RfListenTool()
    tool.init(ctx)
    tool._listening = True
    before = tool._freq_mhz
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == before


def test_scan_sweep_progress_changes_the_picture(ctx):
    from tools.rf.rf_scan import RfScanTool
    tool = RfScanTool()
    tool.init(ctx)
    tool._scanning = True
    tool._stage = "sweep"
    tool._probe = (433.92, 2, 46)
    early = _render(tool)
    tool._probe = (433.92, 40, 46)
    late = _render(tool)
    assert _diff(early, late)


def test_bruteforce_idle_shows_size_and_running_shows_progress(ctx):
    from tools.rf.rf_bruteforce import RfBruteforceTool, _format_eta
    tool = RfBruteforceTool()
    tool.init(ctx)
    small = _render(tool)
    tool._bits = 24
    big = _render(tool)
    assert _diff(small, big)
    tool._running = True
    tool._current_code = 10
    a = _render(tool)
    tool._current_code = 2000
    assert _diff(a, _render(tool))
    assert _format_eta(30) == "~30 sec" and _format_eta(600) == "~10 min"
    assert _format_eta(7200 * 3) == "~6 hours" and _format_eta(86400 * 5) == "~5 days"
    tool.deinit(ctx)


def test_signal_gen_preview_follows_the_key(ctx):
    from tools.rf.rf_signal_gen import RfSignalGenTool
    tool = RfSignalGenTool()
    tool.init(ctx)
    a = _render(tool)
    tool._key = 0xFFFFFF
    assert _diff(a, _render(tool))


def test_spectrum_states_render_and_differ(ctx):
    from tools.rf.rf_spectrum import RfSpectrumTool
    tool = RfSpectrumTool()
    tool.init(ctx)
    tool._running = False
    time.sleep(0.05)
    sweeping = _render(tool)
    tool._locked, tool._locked_freq, tool._locked_rssi = True, 433.93, -57.0
    locked = _render(tool)
    tool._locked = False
    tool._error = "No RF hardware detected"
    error = _render(tool)
    assert _diff(sweeping, locked) and _diff(locked, error)
