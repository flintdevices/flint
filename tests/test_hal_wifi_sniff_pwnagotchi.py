import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import threading
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def test_wifi_sniff_pwnagotchi_on_base():
    assert hasattr(FlintHAL, "wifi_sniff_pwnagotchi")
    assert getattr(
        inspect.getattr_static(FlintHAL, "wifi_sniff_pwnagotchi"),
        "__isabstractmethod__",
        False,
    )


def test_mock_wifi_sniff_pwnagotchi_returns_peers():
    hal = get_hal()
    peers: list[dict] = []
    stop = threading.Event()

    def on_peer(p: dict) -> None:
        peers.append(p)
        stop.set()

    hal.wifi_sniff_pwnagotchi("wlan0mon", on_peer, stop.is_set)
    assert len(peers) > 0


def test_mock_wifi_sniff_pwnagotchi_peer_schema():
    hal = get_hal()
    peers: list[dict] = []

    hal.wifi_sniff_pwnagotchi("wlan0mon", peers.append, lambda: len(peers) >= 1)

    assert len(peers) > 0
    peer = peers[0]
    required_keys = {"name", "face", "pwnd_tot", "pwnd_run", "uptime", "version", "rssi", "bssid"}
    assert required_keys.issubset(peer.keys()), f"Missing keys: {required_keys - peer.keys()}"
    assert isinstance(peer["name"], str)
    assert isinstance(peer["face"], str)
    assert isinstance(peer["pwnd_tot"], int)
    assert isinstance(peer["pwnd_run"], int)
    assert isinstance(peer["uptime"], int)
    assert isinstance(peer["version"], str)
    assert isinstance(peer["rssi"], int)
    assert isinstance(peer["bssid"], str)
