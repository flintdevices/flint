import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import threading

from flint.hal.base import FlintHAL
from flint.hal.factory import get_hal


def test_wifi_sniff_beacons_on_base_is_abstract():
    assert hasattr(FlintHAL, "wifi_sniff_beacons")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_sniff_beacons"),
        "__isabstractmethod__",
        False,
    )


def test_real_wifi_sniff_beacons_forwards_window_timeout(monkeypatch):
    import scapy.all

    from flint.hal.real.wifi import RealWifiHAL

    calls = []
    monkeypatch.setattr(scapy.all, "sniff", lambda **kwargs: calls.append(kwargs))
    hal = RealWifiHAL(exec_fn=lambda _argv: (0, ""))

    hal.sniff_beacons("wlan0", lambda _beacon: None, lambda: False, timeout=2.0)

    assert calls[0]["timeout"] == 2.0


def test_mock_wifi_sniff_beacons_calls_on_beacon_with_expected_schema():
    hal = get_hal()
    received: list[dict] = []
    calls = [0]

    def on_beacon(ap: dict) -> None:
        received.append(ap)

    def stop_flag() -> bool:
        calls[0] += 1
        return calls[0] > 3

    hal.wifi_sniff_beacons("wlan0mon", on_beacon, stop_flag)

    assert len(received) > 0
    for ap in received:
        assert "ssid" in ap
        assert "bssid" in ap
        assert "channel" in ap
        assert "rssi" in ap
        assert isinstance(ap["ssid"], str)
        assert isinstance(ap["bssid"], str)
        assert isinstance(ap["channel"], int)
        assert isinstance(ap["rssi"], int)


def test_mock_wifi_sniff_beacons_respects_stop_flag():
    hal = get_hal()
    received: list[dict] = []

    def on_beacon(ap: dict) -> None:
        received.append(ap)

    def stop_flag() -> bool:
        return True  # stop immediately

    hal.wifi_sniff_beacons("wlan0mon", on_beacon, stop_flag)
    assert len(received) == 0


def test_mock_wifi_sniff_beacons_allows_repeated_bssid():
    hal = get_hal()
    received: list[dict] = []
    calls = [0]

    def on_beacon(ap: dict) -> None:
        received.append(ap)

    def stop_flag() -> bool:
        calls[0] += 1
        return calls[0] > 20

    hal.wifi_sniff_beacons("wlan0mon", on_beacon, stop_flag)

    bssids = [ap["bssid"] for ap in received]
    assert any(bssids.count(b) > 1 for b in bssids), (
        "HAL must not deduplicate beacons; deduplication is the tool's responsibility"
    )


def test_mock_wifi_sniff_beacons_is_thread_safe():
    hal = get_hal()
    results: list[list] = []
    errors: list[Exception] = []

    def run() -> None:
        received: list[dict] = []
        count = [0]

        def on_beacon(ap: dict) -> None:
            received.append(ap)

        def stop_flag() -> bool:
            count[0] += 1
            return count[0] > 2

        try:
            hal.wifi_sniff_beacons("wlan0mon", on_beacon, stop_flag)
            results.append(received)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 3
