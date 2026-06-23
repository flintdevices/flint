import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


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
    """Confirming the param screen (TAB to button, then OK) advances to SCAN."""
    from tools.wifi.evil_twin import EvilTwinTool
    t = EvilTwinTool()
    t.init(ctx)
    # TAB jumps focus to the RUN button; OK submits
    t.on_key(ctx, "TAB")
    t.on_key(ctx, "OK")
    assert t.current_view == "SCAN"
    t.deinit(ctx)
