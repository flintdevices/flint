import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _capture_iface(ctx, hal_method_name: str) -> list:
    """Monkeypatch a ctx.hal sniff/monitor method to record the interface it
    is called with, then stop the background worker that called it by
    raising immediately -- short-circuits the (otherwise looping) mock sniff
    implementations so the test does not need to wait out their loop.
    """
    calls: list = []
    original = getattr(ctx.hal, hal_method_name)

    def _recording(interface, *args, **kwargs):
        calls.append(interface)
        raise RuntimeError("stop-test")

    setattr(ctx.hal, hal_method_name, _recording)
    return calls, original


def _wait_until(predicate, timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


# ── probe_scan ────────────────────────────────────────────────────────────────

def test_probe_scan_stores_iface_on_init(ctx):
    from tools.wifi.probe_scan import ProbeScan
    t = ProbeScan()
    t.init(ctx)
    # mock returns ["eth0", "wlan0", "wlan0mon"]; first wlan* is "wlan0"
    assert t._iface == "wlan0"
    t.deinit(ctx)


def test_probe_scan_iface_not_eth(ctx):
    from tools.wifi.probe_scan import ProbeScan
    t = ProbeScan()
    t.init(ctx)
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── multissid_tracker ─────────────────────────────────────────────────────────

def test_multissid_tracker_stores_iface_on_init(ctx):
    from tools.wifi.multissid_tracker import MultiSSIDTracker
    t = MultiSSIDTracker()
    t.init(ctx)
    assert t._iface == "wlan0"
    t.deinit(ctx)


def test_multissid_tracker_iface_not_eth(ctx):
    from tools.wifi.multissid_tracker import MultiSSIDTracker
    t = MultiSSIDTracker()
    t.init(ctx)
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── beacon_monitor ─────────────────────────────────────────────────────────────

def test_beacon_monitor_stores_iface_on_init(ctx):
    from tools.wifi.beacon_monitor import BeaconMonitor
    t = BeaconMonitor()
    t.init(ctx)
    t._stop_event.set()  # stop the worker immediately
    assert t._iface == "wlan0"
    t.deinit(ctx)


def test_beacon_monitor_iface_not_eth(ctx):
    from tools.wifi.beacon_monitor import BeaconMonitor
    t = BeaconMonitor()
    t.init(ctx)
    t._stop_event.set()
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── packet_monitor ─────────────────────────────────────────────────────────────

def test_packet_monitor_stores_iface_on_init(ctx):
    from tools.wifi.packet_monitor import PacketMonitor
    t = PacketMonitor()
    t.init(ctx)
    t._stop_event.set()
    assert t._iface == "wlan0"
    t.deinit(ctx)


def test_packet_monitor_iface_not_eth(ctx):
    from tools.wifi.packet_monitor import PacketMonitor
    t = PacketMonitor()
    t.init(ctx)
    t._stop_event.set()
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── station_scan ──────────────────────────────────────────────────────────────

def test_station_scan_stores_iface_on_init(ctx):
    from tools.wifi.station_scan import StationScanTool
    t = StationScanTool()
    t.init(ctx)
    t._running = False
    assert t._iface == "wlan0"
    t.deinit(ctx)


# ── mac_tracker ───────────────────────────────────────────────────────────────

def test_mac_tracker_stores_iface_on_init(ctx):
    from tools.wifi.mac_tracker import MACTracker
    t = MACTracker()
    t.init(ctx)
    t._running = False
    assert t._iface == "wlan0"
    t.deinit(ctx)


def test_mac_tracker_deinit_disables_monitor_mode(ctx):
    """deinit must call wifi_disable_monitor_mode to avoid leaking monitor state."""
    calls = []
    original = ctx.hal.wifi_disable_monitor_mode
    ctx.hal.wifi_disable_monitor_mode = lambda iface: calls.append(iface)
    from tools.wifi.mac_tracker import MACTracker
    t = MACTracker()
    t.init(ctx)
    t._mon_iface = "wlan0mon"  # simulate worker having set it
    t._running = False
    t.deinit(ctx)
    ctx.hal.wifi_disable_monitor_mode = original
    assert calls, "deinit must call wifi_disable_monitor_mode"


def test_mac_tracker_deinit_idempotent(ctx):
    from tools.wifi.mac_tracker import MACTracker
    t = MACTracker()
    t.init(ctx)
    t._running = False
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise


# ── eapol_inject ──────────────────────────────────────────────────────────────

def test_eapol_inject_stores_iface_on_init(ctx):
    from tools.wifi.eapol_inject import EapolInjectTool
    t = EapolInjectTool()
    t.init(ctx)
    t._stop_flag = True
    t._running = False
    # new code uses first wlan* = "wlan0"
    assert t._iface.startswith("wlan")
    t.deinit(ctx)


def test_eapol_inject_iface_not_eth(ctx):
    from tools.wifi.eapol_inject import EapolInjectTool
    t = EapolInjectTool()
    t.init(ctx)
    t._stop_flag = True
    t._running = False
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── evil_twin_detect ──────────────────────────────────────────────────────────

def test_evil_twin_detect_iface_is_wlan_on_init(ctx):
    from tools.wifi.evil_twin_detect import EvilTwinDetect
    t = EvilTwinDetect()
    t.init(ctx)
    t._stop_event.set()
    assert t._iface.startswith("wlan"), f"expected wlan*, got {t._iface!r}"
    t.deinit(ctx)


def test_evil_twin_detect_iface_not_eth(ctx):
    from tools.wifi.evil_twin_detect import EvilTwinDetect
    t = EvilTwinDetect()
    t.init(ctx)
    t._stop_event.set()
    assert not t._iface.startswith("eth")
    t.deinit(ctx)


# ── pwnagotchi ────────────────────────────────────────────────────────────────

def test_pwnagotchi_stores_iface_on_init(ctx):
    from tools.wifi.pwnagotchi import PwnagotchiDetector
    t = PwnagotchiDetector()
    t.init(ctx)
    t._stop_event.set()
    assert t._iface.startswith("wlan"), f"expected wlan*, got {t._iface!r}"
    t.deinit(ctx)


# ── human_detector ────────────────────────────────────────────────────────────

def test_human_detector_iface_is_wlan_on_init(ctx):
    from tools.wifi.human_detector import HumanDetector
    t = HumanDetector()
    t.init(ctx)
    assert _wait_until(lambda: t._iface is not None)
    t._stop.set()
    # sys_net_interfaces returns ["eth0", "wlan0", "wlan0mon"]; first wlan* = "wlan0"
    assert t._iface is not None
    assert t._iface.startswith("wlan"), f"expected wlan*, got {t._iface!r}"
    t.deinit(ctx)


# ── evil_twin ─────────────────────────────────────────────────────────────────

def test_evil_twin_initial_view_is_config(ctx):
    """After init, the tool should show CONFIG (not SCAN) when adapter choice is needed."""
    from tools.wifi.evil_twin import EvilTwinTool
    t = EvilTwinTool()
    t.init(ctx)
    assert t.current_view == "CONFIG"
    t.deinit(ctx)


def test_evil_twin_back_from_config_exits(ctx):
    from tools.wifi.evil_twin import EvilTwinTool
    t = EvilTwinTool()
    t.init(ctx)
    result = t.on_key(ctx, "BACK")
    assert result == "BACK"
    t.deinit(ctx)


def test_evil_twin_ok_from_config_advances_to_scan(ctx):
    """Confirming the param screen (key 4 = Run, ADR-0022) advances to SCAN."""
    from tools.wifi.evil_twin import EvilTwinTool
    t = EvilTwinTool()
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    assert t.current_view == "SCAN"
    t.deinit(ctx)


# ── regression: workers must use the HAL's monitor-capable adapter, not ───────
# ── just the first "wlan*" name (flintdevices/flint#293) ──────────────────────
#
# The mock HAL's sys_net_interfaces() returns ["eth0", "wlan0", "wlan0mon"] and
# wifi_monitor_iface() always picks "wlan0mon" as the monitor-capable one --
# deliberately different from the naive "first wlan*" pick ("wlan0"), so these
# tests fail if a tool reverts to the old heuristic for the interface it
# actually switches into monitor mode / sniffs on.

def test_beacon_monitor_uses_monitor_capable_iface(ctx):
    from tools.wifi.beacon_monitor import BeaconMonitor
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = BeaconMonitor()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._stop_event.set()
        t.deinit(ctx)


def test_packet_monitor_uses_monitor_capable_iface(ctx):
    from tools.wifi.packet_monitor import PacketMonitor
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = PacketMonitor()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._stop_event.set()
        t.deinit(ctx)


def test_probe_scan_uses_monitor_capable_iface(ctx):
    from tools.wifi.probe_scan import ProbeScan
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = ProbeScan()
    try:
        t.init(ctx)
        t._toggle_capture()  # starts the sniff worker (OK / KEY1 in on_key)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._running = False
        t.deinit(ctx)


def test_multissid_tracker_uses_monitor_capable_iface(ctx):
    from tools.wifi.multissid_tracker import MultiSSIDTracker
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = MultiSSIDTracker()
    try:
        t.init(ctx)
        t._toggle_capture()  # starts the sniff worker (OK / KEY1 in on_key)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._running = False
        t.deinit(ctx)


def test_station_scan_uses_monitor_capable_iface(ctx):
    from tools.wifi.station_scan import StationScanTool
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = StationScanTool()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._running = False
        t.deinit(ctx)


def test_mac_tracker_uses_monitor_capable_iface(ctx):
    from tools.wifi.mac_tracker import MACTracker
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = MACTracker()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._running = False
        t.deinit(ctx)


def test_evil_twin_detect_uses_monitor_capable_iface(ctx):
    from tools.wifi.evil_twin_detect import EvilTwinDetect
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = EvilTwinDetect()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._stop_event.set()
        t._running = False
        t.deinit(ctx)


def test_human_detector_uses_monitor_capable_iface(ctx):
    from tools.wifi.human_detector import HumanDetector
    calls, original = _capture_iface(ctx, "wifi_monitor_mode")
    t = HumanDetector()
    try:
        t.init(ctx)
        # monitor-mode entry now runs in the sniff worker, not init()
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_monitor_mode = original
        t._stop.set()
        t.deinit(ctx)


def test_eapol_inject_uses_monitor_capable_iface(ctx):
    from tools.wifi.eapol_inject import EapolInjectTool
    calls, original = _capture_iface(ctx, "wifi_sniff_eapol")
    t = EapolInjectTool()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_sniff_eapol = original
        t._stop_flag = True
        t._running = False
        t.deinit(ctx)


def test_pwnagotchi_uses_monitor_capable_iface(ctx):
    from tools.wifi.pwnagotchi import PwnagotchiDetector
    calls, original = _capture_iface(ctx, "wifi_sniff_pwnagotchi")
    t = PwnagotchiDetector()
    try:
        t.init(ctx)
        time.sleep(0.05)
        assert calls == ["wlan0mon"]
    finally:
        ctx.hal.wifi_sniff_pwnagotchi = original
        t._stop_event.set()
        t._running = False
        t.deinit(ctx)


def test_handshake_capture_default_iface_is_monitor_capable(ctx):
    from tools.wifi.handshake_capture import HandshakeCapture
    t = HandshakeCapture()
    t.init(ctx)
    t._warning.acknowledged = True
    t._enter_config(ctx)
    assert t._param_screen is not None
    assert t._param_screen.values["iface"] == "wlan0mon"
    t.deinit(ctx)
