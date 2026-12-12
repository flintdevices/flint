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

def test_connect_calls_nmcli_with_ssid_and_password():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        return (0, "Device 'wlan0' successfully activated.\n")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.connect("MySSID", "s3cr3t")

    nmcli_calls = [a for a in calls if a and a[0] == "nmcli"]
    assert len(nmcli_calls) >= 1
    connect_call = next((a for a in nmcli_calls if "connect" in a and "wifi" in a), None)
    assert connect_call is not None
    assert "MySSID" in connect_call
    assert "s3cr3t" in connect_call


def test_disconnect_calls_nmcli_device_disconnect():
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disconnect()

    cmds = [" ".join(a) for a in calls]
    assert any("nmcli device disconnect" in c for c in cmds)


# ---------------------------------------------------------------------------
# monitor_mode() — always the privileged helper, never airmon-ng
#
# airmon-ng is a shell script that checks the UID ("Run it as root"); file
# capabilities do not satisfy that check (and the kernel ignores setcap on
# scripts anyway), so flint must never route through it. See issue
# flint-community#4.
# ---------------------------------------------------------------------------

def _airmon_present_exec(calls):
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["which", "airmon-ng"]:
            return (0, "/usr/sbin/airmon-ng\n")
        if argv[0] == "airmon-ng":
            return (1, "Run it as root\n")
        return (0, "")
    return exec_fn


def test_monitor_mode_uses_helper_even_when_airmon_installed():
    calls: list[list[str]] = []
    hal = RealWifiHAL(exec_fn=_airmon_present_exec(calls))

    result = hal.monitor_mode("wlan0")

    cmds = [" ".join(c) for c in calls]
    assert any("flint-iface-monitor wlan0" in c for c in cmds)
    assert not any("airmon-ng" in c for c in cmds)
    assert result == "wlan0"


def test_disable_monitor_mode_uses_helper_even_when_airmon_installed():
    calls: list[list[str]] = []
    hal = RealWifiHAL(exec_fn=_airmon_present_exec(calls))

    hal.disable_monitor_mode("wlan0")

    cmds = [" ".join(c) for c in calls]
    assert any("flint-iface-managed wlan0" in c for c in cmds)
    assert not any("airmon-ng" in c for c in cmds)


def test_monitor_mode_uses_helper_when_airmon_missing():
    calls: list[list[str]] = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    assert hal.monitor_mode("wlan0") == "wlan0"
    assert any("flint-iface-monitor wlan0" in " ".join(c) for c in calls)


def test_disable_monitor_mode_uses_helper_when_airmon_missing():
    calls: list[list[str]] = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disable_monitor_mode("wlan0mon")
    assert any("flint-iface-managed wlan0mon" in " ".join(c) for c in calls)


def test_monitor_mode_wrapper_failure_raises_unavailable():
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["which", "airmon-ng"]:
            return (1, "")
        if "/usr/lib/flint/helpers/flint-iface-monitor" in argv[0]:
            return (1, "ip link set wlan0 down failed\n")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError, match="flint-iface-monitor failed"):
        hal.monitor_mode("wlan0")


def test_disable_monitor_mode_wrapper_failure_raises_unavailable():
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["which", "airmon-ng"]:
            return (1, "")
        if "/usr/lib/flint/helpers/flint-iface-managed" in argv[0]:
            return (1, "iw dev wlan0mon set type managed failed\n")
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError, match="flint-iface-managed failed"):
        hal.disable_monitor_mode("wlan0mon")


# ---------------------------------------------------------------------------
# connect() — nmcli only
# ---------------------------------------------------------------------------



def test_connect_uses_nmcli_device_wifi_connect():
    """connect() must call 'nmcli device wifi connect' — never wpa_cli."""
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.connect("MyNet", "secret")

    nmcli_calls = [a for a in calls if a and a[0] == "nmcli"]
    wpa_calls   = [a for a in calls if a and a[0] == "wpa_cli"]

    assert len(nmcli_calls) >= 1, "Expected at least one nmcli call"
    assert wpa_calls == [], f"connect() must not call wpa_cli, got: {wpa_calls}"

    connect_call = next(
        (a for a in nmcli_calls if "connect" in a and "wifi" in a), None
    )
    assert connect_call is not None, f"No 'nmcli ... wifi connect' call found in {nmcli_calls}"
    assert "MyNet" in connect_call
    assert "secret" in connect_call


def test_connect_raises_on_nmcli_failure():
    """connect() raises FlintHWUnavailableError when nmcli returns non-zero."""
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        return (1, "Error: No such network")

    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError):
        hal.connect("BadNet", "wrong")


def test_disconnect_uses_nmcli():
    """disconnect() must call nmcli — never wpa_cli disconnect."""
    calls = []

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        return (0, "")

    hal = RealWifiHAL(exec_fn=exec_fn)
    hal.disconnect()

    wpa_calls = [a for a in calls if a and a[0] == "wpa_cli"]
    assert wpa_calls == [], f"disconnect() must not call wpa_cli, got: {wpa_calls}"

    nmcli_calls = [a for a in calls if a and a[0] == "nmcli"]
    assert len(nmcli_calls) >= 1


# ---------------------------------------------------------------------------
# monitor_mode() — privilege guard
# ---------------------------------------------------------------------------

def test_monitor_mode_raises_on_permission_error():
    """monitor_mode() raises FlintHWUnavailableError when ip/iw return non-zero."""
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        if argv[:1] == ["which"]:
            return (1, "")  # airmon-ng not available
        return (1, "Operation not permitted")

    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError, match="[Pp]ermission|[Pp]rivileg|[Oo]peration"):
        hal.monitor_mode("wlan0")


def test_disable_monitor_mode_raises_on_permission_error():
    """disable_monitor_mode() raises FlintHWUnavailableError when ip/iw return non-zero."""
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv[:2] == ["iw", "dev"]:
            return (0, IW_DEV_OUTPUT)
        if argv[:1] == ["which"]:
            return (1, "")
        return (1, "Operation not permitted")

    hal = RealWifiHAL(exec_fn=exec_fn)
    with pytest.raises(FlintHWUnavailableError, match="[Pp]ermission|[Pp]rivileg|[Oo]peration"):
        hal.disable_monitor_mode("wlan0")


# ---------------------------------------------------------------------------
# status() — channel + rssi from iw dev link
# ---------------------------------------------------------------------------


def test_status_parses_channel_and_rssi_5ghz():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "\tInterface wlan0\n"
    iw_link_out = (
        "Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n"
        "\tSSID: MyNet\n"
        "\tfreq: 5180\n"
        "\tsignal: -48 dBm\n"
    )
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "MyNet:802-11-wireless\n"
    ip_addr_out = "2: wlan0    inet 192.168.1.10/24 brd 192.168.1.255 scope global wlan0\n"

    calls = iter([
        (0, nmcli_radio_out),    # nmcli radio
        (0, nmcli_conn_out),     # nmcli connection show (NAME,TYPE)
        (0, iw_dev_out),         # _detect_interface for ip addr show
        (0, ip_addr_out),        # ip -4 -o addr show wlan0
        (0, iw_dev_out),         # _detect_interface for iw link
        (0, iw_link_out),        # iw dev wlan0 link
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] == 36    # (5180 - 5000) // 5
    assert s["rssi"] == -48


def test_status_parses_channel_and_rssi_24ghz():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "\tInterface wlan0\n"
    iw_link_out = (
        "Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n"
        "\tSSID: MyNet\n"
        "\tfreq: 2437\n"
        "\tsignal: -55 dBm\n"
    )
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "MyNet:802-11-wireless\n"
    ip_addr_out = "2: wlan0    inet 192.168.1.10/24 brd 192.168.1.255 scope global wlan0\n"

    calls = iter([
        (0, nmcli_radio_out),
        (0, nmcli_conn_out),     # nmcli connection show (NAME,TYPE)
        (0, iw_dev_out),         # _detect_interface for ip addr show
        (0, ip_addr_out),        # ip -4 -o addr show wlan0
        (0, iw_dev_out),         # _detect_interface for iw link
        (0, iw_link_out),        # iw dev wlan0 link
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] == 6     # (2437 - 2407) // 5
    assert s["rssi"] == -55


def test_status_returns_none_channel_rssi_when_disconnected():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "\tInterface wlan0\n"
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "\n"

    calls = iter([
        (0, nmcli_radio_out),    # nmcli radio
        (0, nmcli_conn_out),     # nmcli connection show (no active conn)
        (0, iw_dev_out),         # _detect_interface for iw link
        (0, "Not connected.\n"), # iw dev wlan0 link
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] is None
    assert s["rssi"] is None


# ---------------------------------------------------------------------------
# interfaces() — monitor-capable interface listing with current mode
# ---------------------------------------------------------------------------

IW_DEV_TWO_IFACES = """\
phy#1
\tInterface wlan1
\t\tifindex 5
\t\ttype monitor
phy#0
\tInterface wlan0
\t\tifindex 3
\t\ttype managed
"""

IW_PHY_MONITOR = "Supported interface modes:\n\t * managed\n\t * monitor\n"
IW_PHY_NO_MONITOR = "Supported interface modes:\n\t * managed\n\t * AP\n"


def _interfaces_exec(phy_info: dict[str, str], drivers: dict[str, str]):
    def exec_fn(argv: list[str]) -> tuple[int, str]:
        if argv == ["iw", "dev"]:
            return (0, IW_DEV_TWO_IFACES)
        if argv[:2] == ["iw", "phy"] and argv[3] == "info":
            return (0, phy_info.get(argv[2], ""))
        if argv[0] == "readlink":
            for iface, drv in drivers.items():
                if f"/{iface}/" in argv[1] or argv[1].endswith(f"{iface}/device/driver"):
                    return (0, f"../../../bus/usb/drivers/{drv}\n")
            return (1, "")
        return (1, "")
    return exec_fn


def test_interfaces_lists_only_monitor_capable_with_mode():
    hal = RealWifiHAL(exec_fn=_interfaces_exec(
        {"phy1": IW_PHY_MONITOR, "phy0": IW_PHY_NO_MONITOR}, {"wlan1": "mt76x2u"}
    ))

    assert hal.interfaces() == [
        {"name": "wlan1", "mode": "monitor", "usb": True},
    ]


def test_interfaces_reports_managed_mode_and_non_usb():
    hal = RealWifiHAL(exec_fn=_interfaces_exec(
        {"phy1": IW_PHY_NO_MONITOR, "phy0": IW_PHY_MONITOR}, {}
    ))

    assert hal.interfaces() == [
        {"name": "wlan0", "mode": "managed", "usb": False},
    ]


def test_interfaces_empty_when_no_phy_supports_monitor():
    hal = RealWifiHAL(exec_fn=_interfaces_exec(
        {"phy1": IW_PHY_NO_MONITOR, "phy0": IW_PHY_NO_MONITOR}, {}
    ))
    assert hal.interfaces() == []


def test_interfaces_raises_when_iw_dev_fails():
    hal = RealWifiHAL(exec_fn=lambda argv: (1, "iw: not found"))
    with pytest.raises(FlintHWUnavailableError):
        hal.interfaces()


# ---------------------------------------------------------------------------
# sniff_* methods — must raise FlintHWUnavailableError when scapy is missing
# (issue #154: sniff_beacons/sniff_pwnagotchi returned silently instead)
# ---------------------------------------------------------------------------

@pytest.fixture
def no_scapy(monkeypatch):
    """Simulate `scapy` being uninstalled for the duration of the test.

    Setting sys.modules['scapy'] = None makes any `import scapy` or
    `from scapy.xxx import yyy` raise ImportError, mirroring a genuinely
    missing dependency without needing scapy to actually be absent.
    """
    import sys
    monkeypatch.setitem(sys.modules, "scapy", None)
    monkeypatch.setitem(sys.modules, "scapy.all", None)
    monkeypatch.setitem(sys.modules, "scapy.layers", None)
    monkeypatch.setitem(sys.modules, "scapy.layers.dot11", None)
    monkeypatch.setitem(sys.modules, "scapy.layers.eap", None)


def test_sniff_probes_raises_when_scapy_missing(no_scapy):
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    with pytest.raises(FlintHWUnavailableError, match="scapy is not installed"):
        hal.sniff_probes("wlan0mon", lambda *a: None, lambda: True)


def test_sniff_probes_does_not_pass_kernel_bpf_filter(monkeypatch):
    """Regression test: a kernel-level filter= string fails to compile on an
    interface libpcap doesn't recognize as 802.11 (e.g. nexmon onboard
    monitor mode on CYW43439, which the kernel still reports as plain
    Ethernet) -- "Cannot set filter: Failed to compile filter expression",
    confirmed on real hardware 2026-12-11. sniff_probes must filter by
    type/subtype in Python instead, like sniff_beacons already does.
    """
    from scapy.all import sniff as real_sniff

    captured_kwargs = {}

    def fake_sniff(**kwargs):
        captured_kwargs.update(kwargs)

    monkeypatch.setattr("scapy.all.sniff", fake_sniff)
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    hal.sniff_probes("wlan0mon", lambda *a: None, lambda: True)

    assert "filter" not in captured_kwargs
    assert real_sniff is not fake_sniff  # sanity: we didn't break the real import


def test_sniff_probes_filters_probe_requests_by_type_subtype_in_python(monkeypatch):
    from scapy.layers.dot11 import Dot11, Dot11Beacon, Dot11Elt, Dot11ProbeReq

    seen = []

    def fake_sniff(prn=None, **kwargs):
        probe_req = (
            Dot11(addr2="11:22:33:44:55:66", addr3="ff:ff:ff:ff:ff:ff")
            / Dot11ProbeReq()
            / Dot11Elt(ID=0, info=b"flintlab")
        )
        beacon = (
            Dot11(addr2="aa:bb:cc:dd:ee:ff", addr3="ff:ff:ff:ff:ff:ff")
            / Dot11Beacon()
            / Dot11Elt(ID=0, info=b"not-a-probe")
        )
        prn(probe_req)
        prn(beacon)

    monkeypatch.setattr("scapy.all.sniff", fake_sniff)
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    hal.sniff_probes("wlan0mon", lambda mac, ssid, rssi: seen.append((mac, ssid)), lambda: True)

    assert seen == [("11:22:33:44:55:66".upper(), "flintlab")]


def test_sniff_eapol_raises_when_scapy_missing(no_scapy):
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    with pytest.raises(FlintHWUnavailableError, match="scapy is not installed"):
        hal.sniff_eapol("wlan0mon", lambda *a: None, lambda: True)


def test_sniff_beacons_raises_when_scapy_missing(no_scapy):
    """Regression test for #154: sniff_beacons used to `return` silently."""
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    with pytest.raises(FlintHWUnavailableError, match="scapy is not installed"):
        hal.sniff_beacons("wlan0mon", lambda *a: None, lambda: True)


def test_sniff_pwnagotchi_raises_when_scapy_missing(no_scapy):
    """Regression test for #154: sniff_pwnagotchi used to `return` silently."""
    hal = RealWifiHAL(exec_fn=lambda argv: (0, ""))
    with pytest.raises(FlintHWUnavailableError, match="scapy is not installed"):
        hal.sniff_pwnagotchi("wlan0mon", lambda *a: None, lambda: True)
