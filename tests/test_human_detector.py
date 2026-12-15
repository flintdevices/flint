import os
os.environ["FLINT_MOCK_HAL"] = "1"

import math
import threading
import time

import pytest

from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.wifi.human_detector import _THRESHOLD_STEP

_TAU = math.tau


def _variance(values: list[float]) -> float:
    """Population variance — same formula the tool uses."""
    from tools.wifi.human_detector import _population_variance
    return _population_variance(values)


def test_variance_engine_known_values():
    # [10, 20] → mean=15, squared diffs=[25,25], var=25
    assert _variance([10.0, 20.0]) == pytest.approx(25.0)


def test_variance_engine_constant_returns_zero():
    assert _variance([-60.0, -60.0, -60.0]) == pytest.approx(0.0)


def test_variance_engine_single_value():
    assert _variance([-50.0]) == pytest.approx(0.0)


def test_variance_engine_empty():
    assert _variance([]) == pytest.approx(0.0)


def test_normalisation_autoscale():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    eng.push_rssi(-60.0)
    eng.push_rssi(-50.0)  # variance = 25
    eng.tick()
    first = eng.motion_now
    # push bigger swing — autoscale must grow
    for _ in range(30):
        eng.push_rssi(-40.0)
        eng.push_rssi(-80.0)
    eng.tick()
    assert eng.motion_now <= 1.0
    assert eng.motion_now >= first or eng.var_max > 25.0


def test_normalised_value_never_exceeds_one():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    for v in [-100.0, 0.0, -100.0, 0.0, -100.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.motion_now <= 1.0


def test_presence_above_threshold():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.01)
    for v in [-60.0, -40.0, -60.0, -40.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.presence is True


def test_presence_below_threshold():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.99)
    for v in [-60.0, -59.0]:
        eng.push_rssi(v)
    eng.tick()
    assert eng.presence is False


def test_calibration_resets_state():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    for v in [-60.0, -40.0]:
        eng.push_rssi(v)
    eng.tick()
    eng.calibrate()
    assert len(eng._rssi_window) == 0
    assert len(eng._motion_history) == 0
    assert eng.var_max == pytest.approx(1.0)


def test_threshold_clamp_upper():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.93)
    eng.adjust_threshold(+0.05)
    assert eng.threshold == pytest.approx(0.95)
    eng.adjust_threshold(+0.05)  # must not exceed 0.95
    assert eng.threshold == pytest.approx(0.95)


def test_threshold_clamp_lower():
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine(threshold=0.07)
    eng.adjust_threshold(-0.05)
    assert eng.threshold == pytest.approx(0.05)
    eng.adjust_threshold(-0.05)  # must not go below 0.05
    assert eng.threshold == pytest.approx(0.05)


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.human_detector import HumanDetector
    return HumanDetector()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("human_detector")
    assert t is not None
    assert t.name
    assert t.category == "WiFi"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)  # must not raise


def test_on_key_f2_f3_are_not_action_slots(tool, ctx):
    """ADR-0022: fn+F-keys are no longer actions; slots are KEY1–KEY5."""
    tool.init(ctx)
    before = tool._engine.threshold
    tool.on_key(ctx, "F2")
    tool.on_key(ctx, "F3")
    assert tool._engine.threshold == pytest.approx(before)
    tool.deinit(ctx)


def test_slot4_toggles_view(tool, ctx):
    tool.init(ctx)
    mode = tool._mode
    tool.on_key(ctx, "KEY4")
    assert tool._mode != mode
    tool.deinit(ctx)


def test_on_key_ok_calibrates(tool, ctx):
    tool.init(ctx)
    time.sleep(0.1)
    tool.on_key(ctx, "OK")
    assert tool._calibrating is True
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_shows_content(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    pixels = [img.getpixel((x, 30)) for x in range(4, 316, 10)]
    assert any(sum(p) > 30 for p in pixels), "Expected visible content"


def test_render_calibrating_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # trigger calibration
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise during calibration
    tool.deinit(ctx)


# ── New tests for the 6 issues found in review ────────────────────────────────


def test_engine_has_lock():
    """HumanDetectorEngine must carry a threading.Lock."""
    from tools.wifi.human_detector import HumanDetectorEngine
    import threading
    eng = HumanDetectorEngine()
    assert hasattr(eng, "_lock"), "engine must have a _lock attribute"
    assert isinstance(eng._lock, type(threading.Lock())), "_lock must be a Lock"


def test_engine_push_rssi_thread_safe():
    """Concurrent push_rssi + tick must not raise RuntimeError."""
    import threading
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    errors = []

    def pusher():
        for _ in range(500):
            try:
                eng.push_rssi(-60.0 + (_ % 20), "AA:BB:CC:DD:EE:01")
            except Exception as e:
                errors.append(e)

    def ticker():
        for _ in range(100):
            try:
                eng.tick()
            except Exception as e:
                errors.append(e)

    t1 = threading.Thread(target=pusher)
    t2 = threading.Thread(target=ticker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert errors == [], f"Thread-safety errors: {errors}"


def test_engine_calibrate_thread_safe():
    """calibrate() called from main thread while tick() runs concurrently must not raise."""
    import threading
    from tools.wifi.human_detector import HumanDetectorEngine
    eng = HumanDetectorEngine()
    for v in [-60.0, -40.0]:
        eng.push_rssi(v)
    errors = []

    def ticker():
        for _ in range(200):
            try:
                eng.tick()
            except Exception as e:
                errors.append(e)

    t = threading.Thread(target=ticker)
    t.start()
    for _ in range(50):
        try:
            eng.calibrate()
        except Exception as e:
            errors.append(e)
    t.join()
    assert errors == [], f"calibrate() thread-safety errors: {errors}"


def test_on_key_back_does_not_call_deinit_twice(tool, ctx):
    """on_key(BACK) must not trigger deinit internally — the shell calls deinit separately."""
    deinit_calls = []
    original_deinit = tool.deinit

    def counting_deinit(c):
        deinit_calls.append(1)
        original_deinit(c)

    tool.deinit = counting_deinit
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK"
    # on_key itself must NOT call deinit — that's the shell's job
    assert len(deinit_calls) == 0, (
        f"on_key(BACK) called deinit {len(deinit_calls)} time(s); it must not"
    )
    tool.deinit(ctx)  # shell's call — must succeed cleanly


def test_deinit_clears_ctx(tool, ctx):
    """deinit must set _ctx = None for re-entry hygiene."""
    tool.init(ctx)
    tool.deinit(ctx)
    assert tool._ctx is None, "_ctx must be None after deinit"


def test_init_with_empty_iface_falls_back_gracefully(tool, ctx):
    """When wifi_monitor_mode raises, the error is surfaced via _error, not silently ignored.

    Monitor-mode entry now runs in the sniff worker (init() must stay < 16 ms),
    so the error arrives asynchronously — poll briefly for it.
    """
    def bad_monitor_mode(iface):
        raise RuntimeError("no wifi interface")
    ctx.hal.wifi_monitor_mode = bad_monitor_mode
    tool.init(ctx)
    deadline = time.monotonic() + 2.0
    while tool._error is None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert tool._error is not None, (
        "init must store an error message when monitor mode fails, not silently fall back"
    )
    tool.deinit(ctx)


def test_init_runs_monitor_mode_in_worker_thread(tool, ctx, monkeypatch):
    """enter_monitor_mode blocks on HAL subprocess calls — it must run off the
    main thread, not inside init() (which would freeze the UI on open)."""
    import threading
    calls: dict = {}

    def spy_enter(ctx, fallback):
        calls["thread"] = threading.current_thread().name
        return "wlan0"

    monkeypatch.setattr("tools.wifi.human_detector.enter_monitor_mode", spy_enter)
    main_thread = threading.current_thread().name
    tool.init(ctx)
    deadline = time.monotonic() + 2.0
    while "thread" not in calls and time.monotonic() < deadline:
        time.sleep(0.02)
    assert calls.get("thread") != main_thread, (
        "enter_monitor_mode must run in the sniff worker, not on the main thread"
    )
    tool.deinit(ctx)


def test_render_shows_error_when_sniff_failed(tool, ctx):
    """When sniffing fails, render must display the error instead of a blank screen."""
    def bad_monitor_mode(iface):
        raise RuntimeError("no wifi")
    ctx.hal.wifi_monitor_mode = bad_monitor_mode
    tool.init(ctx)
    deadline = time.monotonic() + 2.0
    while tool._error is None and time.monotonic() < deadline:
        time.sleep(0.02)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    # If error is shown, the image will have pixels set in the body area
    body_pixels = [img.getpixel((x, 60)) for x in range(4, 316, 10)]
    assert any(sum(p) > 30 for p in body_pixels), "Error message must be rendered"


def test_sniff_loop_error_stored(tool, ctx):
    """When wifi_sniff_beacons raises, the exception must be captured in _error."""
    def broken_sniff(iface, on_beacon, stop_flag):
        raise OSError("permission denied")

    ctx.hal.wifi_sniff_beacons = broken_sniff
    tool.init(ctx)
    # Give the worker thread time to fail
    time.sleep(0.1)
    assert tool._error is not None, "_error must be set when sniff_beacons raises"
    tool.deinit(ctx)


def test_on_key_key2_raises_threshold(tool, ctx):
    """Slot 2 (physical key 5) raises the threshold."""
    tool.init(ctx)
    before = tool._engine.threshold
    tool.on_key(ctx, "KEY2")
    assert tool._engine.threshold == pytest.approx(before + _THRESHOLD_STEP), (
        "KEY2 must raise the threshold"
    )
    tool.deinit(ctx)


def test_on_key_key3_lowers_threshold(tool, ctx):
    """Slot 3 (physical key 6) lowers the threshold."""
    tool.init(ctx)
    before = tool._engine.threshold
    tool.on_key(ctx, "KEY3")
    assert tool._engine.threshold == pytest.approx(before - _THRESHOLD_STEP), (
        "KEY3 must lower the threshold"
    )
    tool.deinit(ctx)


# ── Task 1: Blip/Ripple helpers ───────────────────────────────────────────────


def test_blip_angle_stable_for_bssid():
    """Same BSSID always produces the same angle."""
    from tools.wifi.human_detector import _blip_angle
    a1 = _blip_angle("AA:BB:CC:DD:EE:01")
    a2 = _blip_angle("AA:BB:CC:DD:EE:01")
    assert a1 == a2
    assert 0.0 <= a1 < _TAU


def test_blip_angle_differs_per_bssid():
    """Different BSSIDs produce different angles (for our fixture set)."""
    from tools.wifi.human_detector import _blip_angle
    assert _blip_angle("AA:BB:CC:DD:EE:01") != _blip_angle("AA:BB:CC:DD:EE:02")


def test_blip_radius_strong_rssi():
    """Strong RSSI (-45 dBm) maps to radius <= 0.36 * R."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    r = _blip_radius(-45.0, R)
    assert r <= 0.36 * R, f"Expected radius <= {0.36*R:.1f}, got {r:.1f}"


def test_blip_radius_weak_rssi():
    """Weak RSSI (-90 dBm) maps to radius >= 0.85 * R."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    r = _blip_radius(-90.0, R)
    assert r >= 0.85 * R, f"Expected radius >= {0.85*R:.1f}, got {r:.1f}"


def test_blip_radius_clamps():
    """Extreme RSSI values stay within [0.30R, 0.90R]."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    assert _blip_radius(-10.0, R) == pytest.approx(0.30 * R)
    assert _blip_radius(-120.0, R) == pytest.approx(0.90 * R)


# ── Task 2: Blip lifecycle ────────────────────────────────────────────────────


def test_blip_created_on_beacon(tool, ctx):
    """_on_beacon must create a Blip for a new BSSID."""
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    assert "AA:BB:CC:DD:EE:01" in tool._blips
    tool.deinit(ctx)


def test_blip_updated_on_repeat_beacon(tool, ctx):
    """_on_beacon must update rssi and last_seen for an existing BSSID."""
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    born = tool._blips["AA:BB:CC:DD:EE:01"].born
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -55})
    b = tool._blips["AA:BB:CC:DD:EE:01"]
    assert b.rssi == pytest.approx(-55.0)
    assert b.born == pytest.approx(born)
    tool.deinit(ctx)


def test_blip_cap_at_12(tool, ctx):
    """More than 12 unique BSSIDs: oldest is evicted."""
    tool.init(ctx)
    for i in range(13):
        tool._on_beacon({"bssid": f"AA:BB:CC:DD:EE:{i:02X}", "rssi": -60})
    assert len(tool._blips) == 12
    tool.deinit(ctx)


def test_blip_expires_after_ttl(tool, ctx):
    """Blips not seen for >15 s must be removed by _expire_blips."""
    from tools.wifi.human_detector import _BLIP_TTL
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    tool._blips["AA:BB:CC:DD:EE:01"].last_seen = time.monotonic() - _BLIP_TTL - 1.0
    tool._expire_blips()
    assert "AA:BB:CC:DD:EE:01" not in tool._blips
    tool.deinit(ctx)


# ── Task 3: TAB toggle ────────────────────────────────────────────────────────


def test_tab_toggles_mode(tool, ctx):
    """TAB must cycle simple → radar → simple."""
    tool.init(ctx)
    assert tool._mode == "simple"
    tool.on_key(ctx, "TAB")
    assert tool._mode == "radar"
    tool.on_key(ctx, "TAB")
    assert tool._mode == "simple"
    tool.deinit(ctx)


# ── Task 4: Render dispatch ───────────────────────────────────────────────────


def test_render_radar_does_not_raise(tool, ctx):
    """render() in radar mode must complete without raising."""
    tool.init(ctx)
    tool._mode = "radar"
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ── Task 5: Radar painter content ────────────────────────────────────────────


def test_render_radar_has_content(tool, ctx):
    """Radar mode must draw visible content in the radar area (not blank)."""
    tool.init(ctx)
    tool._mode = "radar"
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    cx, cy, R = 160, 83, 58
    ring_pixels = [
        img.getpixel((int(cx + R * 0.5 * math.cos(a)), int(cy + R * 0.5 * math.sin(a))))
        for a in [i * _TAU / 8 for i in range(8)]
    ]
    assert any(sum(p) > 40 for p in ring_pixels), "Radar grid must be visible"


# ── New tests for issues found in /tool-review ───────────────────────────────


# Issue #4: duplicate tick_loop on rapid re-entry
def test_no_duplicate_tick_loop_on_reinit(tool, ctx):
    """Calling init() twice must not leave two _tick_loop threads running simultaneously.
    We measure engine tick count: a duplicate _tick_loop would cause ~2 ticks/s instead of 1."""
    tool.init(ctx)
    first_worker = tool._tick_worker
    tool.init(ctx)  # simulate rapid re-entry
    time.sleep(0.5)
    # The old tick worker must have stopped
    if first_worker is not None:
        first_worker.join(timeout=2.0)
        assert not first_worker.is_alive(), (
            "Old _tick_loop must stop when init() is called again; "
            "otherwise duplicate workers accumulate"
        )
    tool.deinit(ctx)


# Issue #1/#2/#3: thread safety on _blips and _calibrating
def test_blips_thread_safety_concurrent_beacon_and_expire(tool, ctx):
    """Concurrent _on_beacon from sniff worker and _expire_blips from tick worker must not raise."""
    tool.init(ctx)
    errors = []
    stop = threading.Event()

    def beacon_writer():
        i = 0
        while not stop.is_set():
            try:
                tool._on_beacon({"bssid": f"AA:BB:CC:DD:EE:{i%256:02X}", "rssi": -60})
                i += 1
            except Exception as e:
                errors.append(e)

    def expirer():
        while not stop.is_set():
            try:
                tool._expire_blips()
            except Exception as e:
                errors.append(e)

    t1 = threading.Thread(target=beacon_writer, daemon=True)
    t2 = threading.Thread(target=expirer, daemon=True)
    t1.start()
    t2.start()
    time.sleep(0.3)
    stop.set()
    t1.join(timeout=1.0)
    t2.join(timeout=1.0)
    tool.deinit(ctx)
    assert errors == [], f"Thread-safety errors: {errors}"


def test_calibrating_flag_thread_safety(tool, ctx):
    """on_key(OK) setting _calibrating while _tick_loop reads it must not corrupt state."""
    tool.init(ctx)
    errors = []
    stop = threading.Event()

    def spammer():
        while not stop.is_set():
            try:
                tool.on_key(ctx, "OK")
            except Exception as e:
                errors.append(e)

    t = threading.Thread(target=spammer, daemon=True)
    t.start()
    time.sleep(0.3)
    stop.set()
    t.join(timeout=1.0)
    tool.deinit(ctx)
    assert errors == [], f"Calibrating-flag thread errors: {errors}"


# Issue #6: blip.radius frozen after first beacon
def test_blip_radius_updated_on_subsequent_beacon(tool, ctx):
    """When a known BSSID arrives with a different RSSI, its radius must be updated."""
    from tools.wifi.human_detector import _blip_radius, _RADAR_R
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -90})
    r_weak = tool._blips["AA:BB:CC:DD:EE:01"].radius
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -45})
    r_strong = tool._blips["AA:BB:CC:DD:EE:01"].radius
    expected_strong = _blip_radius(-45.0, _RADAR_R)
    assert r_strong == pytest.approx(expected_strong), (
        f"radius must update on re-beacon: expected {expected_strong:.1f}, got {r_strong:.1f}"
    )
    assert r_strong < r_weak, "Strong RSSI should put the blip closer (smaller radius)"
    tool.deinit(ctx)


# Issue #9: threshold controls missing from the footer
def test_footer_slots_include_threshold_controls(tool, ctx):
    """The positional footer exposes THR+/THR- on slots 2/3 in both modes."""
    tool.init(ctx)
    for mode in ("simple", "radar"):
        tool._mode = mode
        labels = tool._slot_labels()
        assert labels[1:3] == ["THR+", "THR-"], f"threshold slots missing in {mode} mode"
    tool.deinit(ctx)


# Issue #5: sniff loop death invisible to UI
def test_sniff_dead_flag_set_on_sniff_error(tool, ctx):
    """When wifi_sniff_beacons raises, _sniff_dead must be True so the UI can show it."""
    def broken_sniff(iface, on_beacon, stop_flag):
        raise OSError("permission denied")

    ctx.hal.wifi_sniff_beacons = broken_sniff
    tool.init(ctx)
    time.sleep(0.15)
    assert getattr(tool, "_sniff_dead", False) is True, (
        "_sniff_dead must be set to True when sniff_beacons raises"
    )
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool.deinit(ctx)


def test_cli_run_starts_detector(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.human_detector.time.sleep", lambda s: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("starting on" in line for line in lines)
    assert any(e["type"] == "result" for e in events)


def test_cli_run_reports_snapshot(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.human_detector.time.sleep", lambda s: None)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 3

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert "motion_now" in result["data"]
    assert "presence" in result["data"]
    tool.deinit(ctx)


def test_cli_run_reports_no_monitor(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "wifi_monitor_iface", lambda: None)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert any(e["type"] == "result" for e in events)
    result = next(e for e in events if e["type"] == "result")
    assert "error" in result["data"]


# Issue #8: on_key still processes OK/TAB when error is set
def test_on_key_ignores_ok_and_tab_when_error_is_set(tool, ctx):
    """When _error is set, OK and TAB must be no-ops; only BACK should work."""
    tool.init(ctx)
    tool._error = "Monitor mode unavailable: test"
    initial_mode = tool._mode

    # TAB must not toggle mode
    tool.on_key(ctx, "TAB")
    assert tool._mode == initial_mode, "TAB must be ignored when _error is set"

    # OK must not set _calibrating
    tool._calibrating = False
    tool.on_key(ctx, "OK")
    assert tool._calibrating is False, "OK must be ignored when _error is set"

    # BACK must still work
    result = tool.on_key(ctx, "BACK")
    assert result == "BACK", "BACK must still exit when _error is set"
    tool.deinit(ctx)
