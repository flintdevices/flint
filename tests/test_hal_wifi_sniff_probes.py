import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def test_sniff_probes_on_base():
    assert hasattr(FlintHAL, "wifi_sniff_probes")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_sniff_probes"),
        "__isabstractmethod__",
        False,
    )


def _stop_after(n: int):
    """Returns a stop_flag that becomes True after n checks."""
    calls = [0]

    def f() -> bool:
        if calls[0] >= n:
            return True
        calls[0] += 1
        return False

    return f


def test_mock_sniff_probes_calls_callback():
    hal = get_hal()
    results: list[tuple[str, str, object]] = []

    def cb(mac: str, ssid: str, rssi: object) -> None:
        results.append((mac, ssid, rssi))

    hal.wifi_sniff_probes("wlan0mon", cb, _stop_after(8))

    assert len(results) > 0
    mac, ssid, rssi = results[0]
    assert isinstance(mac, str)
    assert ":" in mac
    assert mac == mac.upper()
    assert isinstance(ssid, str)
    assert rssi is None or isinstance(rssi, int)


def test_mock_sniff_probes_includes_named_ssids():
    hal = get_hal()
    ssids: set[str] = set()

    def cb(mac: str, ssid: str, rssi: object) -> None:
        if ssid:
            ssids.add(ssid)

    hal.wifi_sniff_probes("wlan0mon", cb, _stop_after(8))
    assert len(ssids) >= 3


def test_mock_sniff_probes_includes_empty_ssid():
    hal = get_hal()
    empty_seen = False

    def cb(mac: str, ssid: str, rssi: object) -> None:
        nonlocal empty_seen
        if ssid == "":
            empty_seen = True

    hal.wifi_sniff_probes("wlan0mon", cb, _stop_after(8))
    assert empty_seen
