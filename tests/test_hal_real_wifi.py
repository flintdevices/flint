"""Tests for RealWifiHAL using a fake exec_fn (no hardware required)."""
import pytest
from flint.hal.real.wifi import RealWifiHAL
from flint.core.errors import FlintHWUnavailableError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

IW_DEV_OUTPUT = """\
phy#0
	Interface wlan0
		ifindex 3
		wdev 0x1
		addr aa:bb:cc:dd:ee:ff
		type managed
"""

IW_SCAN_OUTPUT = """\
BSS aa:bb:cc:dd:ee:01(on wlan0)
	SSID: FlintLab
	signal: -45.00 dBm
	DS Parameter set: channel 6
	RSN:\t * Version: 1
BSS aa:bb:cc:dd:ee:02(on wlan0)
	SSID: GuestNetwork
	signal: -62.00 dBm
	DS Parameter set: channel 1
	RSN:\t * Version: 1
BSS aa:bb:cc:dd:ee:03(on wlan0)
	SSID: OpenNet
	signal: -80.00 dBm
	DS Parameter set: channel 11
"""

IW_SCAN_EMPTY = ""


def _make_exec(responses: dict):
    """Returns an exec_fn that dispatches by longest matching prefix."""
    sorted_responses = sorted(responses.items(), key=lambda kv: len(kv[0]), reverse=True)

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        full = " ".join(argv)
        for pattern, (code, out) in sorted_responses:
            if full.startswith(pattern):
                return (code, out)
        return (1, f"unknown command: {argv}")
    return exec_fn


# ---------------------------------------------------------------------------
# scan()
# ---------------------------------------------------------------------------

def test_scan_returns_list_of_dicts_with_required_keys():
    exec_fn = _make_exec({
        "iw dev": (0, IW_DEV_OUTPUT),
        "iw dev wlan0 scan": (0, IW_SCAN_OUTPUT),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    results = hal.scan()
    assert isinstance(results, list)
    assert len(results) == 3
    for ap in results:
        assert "ssid" in ap
        assert "bssid" in ap
        assert "rssi" in ap
        assert "channel" in ap
        assert "security" in ap


def test_scan_parses_ssid_and_bssid_correctly():
    exec_fn = _make_exec({
        "iw dev": (0, IW_DEV_OUTPUT),
        "iw dev wlan0 scan": (0, IW_SCAN_OUTPUT),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    results = hal.scan()
    first = results[0]
    assert first["ssid"] == "FlintLab"
    assert first["bssid"] == "aa:bb:cc:dd:ee:01"
    assert first["rssi"] == -45
    assert first["channel"] == 6


def test_scan_detects_security_wpa2_when_rsn_present():
    exec_fn = _make_exec({
        "iw dev": (0, IW_DEV_OUTPUT),
        "iw dev wlan0 scan": (0, IW_SCAN_OUTPUT),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    results = hal.scan()
    assert results[0]["security"] == "WPA2"


def test_scan_detects_open_security_when_no_rsn():
    exec_fn = _make_exec({
        "iw dev": (0, IW_DEV_OUTPUT),
        "iw dev wlan0 scan": (0, IW_SCAN_OUTPUT),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    results = hal.scan()
    open_ap = next(ap for ap in results if ap["ssid"] == "OpenNet")
    assert open_ap["security"] == "OPEN"


def test_scan_returns_empty_list_when_no_networks():
    exec_fn = _make_exec({
        "iw dev": (0, IW_DEV_OUTPUT),
        "iw dev wlan0 scan": (0, IW_SCAN_EMPTY),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    assert hal.scan() == []


def test_scan_raises_when_no_wireless_interface():
    exec_fn = _make_exec({
        "iw dev": (0, ""),  # no wlan interface
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError):
        hal.scan()


def test_scan_raises_when_iw_dev_fails():
    exec_fn = _make_exec({
        "iw dev": (1, "command failed"),
    })
    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError):
        hal.scan()


# ---------------------------------------------------------------------------
# connect() / disconnect()
# ---------------------------------------------------------------------------

def test_connect_calls_wpa_cli_with_correct_args():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["wpa_cli", "add_network"]:
            return (0, "0\n")
        return (0, "OK\n")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.connect("MySSID", "s3cr3t")

    cmds = [" ".join(c) for c in calls]
    assert any("add_network" in c for c in cmds)
    assert any("set_network" in c and "MySSID" in c for c in cmds)
    assert any("set_network" in c and "s3cr3t" in c for c in cmds)
    assert any("enable_network" in c for c in cmds)
    assert any("select_network" in c for c in cmds)


def test_disconnect_calls_wpa_cli_disconnect():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        return (0, "OK\n")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disconnect()

    cmds = [" ".join(c) for c in calls]
    assert any("disconnect" in c for c in cmds)


# ---------------------------------------------------------------------------
# monitor_mode() — airmon-ng with iw fallback
# ---------------------------------------------------------------------------

def test_monitor_mode_uses_airmon_ng_when_available():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["which", "airmon-ng"]:
            return (0, "/usr/sbin/airmon-ng\n")
        if argv[:3] == ["airmon-ng", "start", "wlan0"]:
            return (0, "monitor mode enabled on wlan0mon\n")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.monitor_mode("wlan0")

    cmds = [" ".join(c) for c in calls]
    assert any("airmon-ng start wlan0" in c for c in cmds)


def test_monitor_mode_falls_back_to_iw_when_airmon_missing():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["which", "airmon-ng"]:
            return (1, "")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.monitor_mode("wlan0")

    cmds = [" ".join(c) for c in calls]
    assert any("iw dev wlan0 set type monitor" in c for c in cmds)
    assert any("ip link set wlan0 up" in c for c in cmds)


def test_disable_monitor_mode_uses_airmon_ng_when_available():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["which", "airmon-ng"]:
            return (0, "/usr/sbin/airmon-ng\n")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disable_monitor_mode("wlan0mon")

    cmds = [" ".join(c) for c in calls]
    assert any("airmon-ng stop wlan0mon" in c for c in cmds)


def test_disable_monitor_mode_falls_back_to_iw():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["which", "airmon-ng"]:
            return (1, "")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disable_monitor_mode("wlan0mon")

    cmds = [" ".join(c) for c in calls]
    assert any("iw dev wlan0mon set type managed" in c for c in cmds)
    assert any("ip link set wlan0mon up" in c for c in cmds)
