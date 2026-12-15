import random
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import WifiPort

_MOCK_PWNAGOTCHI_PEERS: list[dict[str, Any]] = [
    {"name": "alpha",   "face": "(^-^)",  "pwnd_tot": 42,  "pwnd_run": 3,  "uptime": 3600, "version": "1.8.4", "rssi": -55, "bssid": "de:ad:be:ef:de:01"},
    {"name": "beta",    "face": "(>_<)",  "pwnd_tot": 137, "pwnd_run": 11, "uptime": 7200, "version": "1.8.5", "rssi": -68, "bssid": "de:ad:be:ef:de:02"},
    {"name": "gamma",   "face": "(o_O)",  "pwnd_tot": 8,   "pwnd_run": 0,  "uptime": 600,  "version": "1.8.4", "rssi": -72, "bssid": "de:ad:be:ef:de:03"},
]


_MOCK_APS: list[dict[str, Any]] = [
    {"ssid": "FlintLab",      "bssid": "AA:BB:CC:DD:EE:01", "rssi": -45, "channel": 6,  "security": "WPA2"},
    {"ssid": "GuestNetwork",  "bssid": "AA:BB:CC:DD:EE:02", "rssi": -62, "channel": 1,  "security": "WPA2"},
    {"ssid": "NETGEAR-5G",    "bssid": "AA:BB:CC:DD:EE:03", "rssi": -71, "channel": 36, "security": "WPA3"},
    {"ssid": "xfinitywifi",   "bssid": "AA:BB:CC:DD:EE:04", "rssi": -80, "channel": 11, "security": "OPEN"},
    {"ssid": "TP-Link_2EF0",  "bssid": "AA:BB:CC:DD:EE:05", "rssi": -55, "channel": 6,  "security": "WPA2"},
    {"ssid": "Linksys00435",  "bssid": "AA:BB:CC:DD:EE:06", "rssi": -68, "channel": 11, "security": "WPA"},
    {"ssid": "FBI_Surveillance_Van_4", "bssid": "AA:BB:CC:DD:EE:07", "rssi": -72, "channel": 3, "security": "WPA2"},
    {"ssid": "HiddenNet",     "bssid": "AA:BB:CC:DD:EE:08", "rssi": -88, "channel": 9,  "security": "WEP"},
]


class MockWifiHAL(WifiPort):
    def __init__(self) -> None:
        self._enabled: bool = True
        self._connected_ssid: str | None = None
        self._iface_modes: dict[str, str] = {"wlan1": "managed", "wlan2": "monitor"}
        self._nexmon_fw_active: bool = True
        self._nexmon_monitor_active: bool = False
        self._nexmon_channel: int = 1

    def scan(self) -> list[dict]:
        time.sleep(0.1)
        aps = []
        for ap in _MOCK_APS:
            entry = dict(ap)
            entry["rssi"] = ap["rssi"] + random.randint(-3, 3)
            aps.append(entry)
        return aps

    def connect(self, ssid: str, password: str) -> None:
        time.sleep(0.05)
        self._connected_ssid = ssid

    def disconnect(self) -> None:
        self._connected_ssid = None

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        # Mirror RealWifiHAL.disable() / ADR-0036: never leave monitor mode
        # active while the radio is off.
        self._nexmon_monitor_active = False
        self._enabled = False
        self._connected_ssid = None

    def status(self) -> dict:
        ip = "192.168.1.42" if self._connected_ssid else None
        channel: int | None = None
        rssi: int | None = None
        if self._connected_ssid:
            for ap in _MOCK_APS:
                if ap["ssid"] == self._connected_ssid:
                    channel = ap["channel"]
                    rssi = ap["rssi"]
                    break
        return {
            "enabled": self._enabled,
            "connected_ssid": self._connected_ssid,
            "ip": ip,
            "channel": channel,
            "rssi": rssi,
        }

    def monitor_mode(self, interface: str) -> str:
        if interface in self._iface_modes:
            self._iface_modes[interface] = "monitor"
        return interface or "wlan0mon"

    def disable_monitor_mode(self, interface: str) -> None:
        if interface in self._iface_modes:
            self._iface_modes[interface] = "managed"

    def ap_up(self, interface: str, gateway_cidr: str) -> None:
        pass

    def ap_down(self, interface: str) -> None:
        pass

    def nat_up(self, interface: str) -> None:
        pass

    def nat_down(self) -> None:
        pass

    def sniff_probes(
        self,
        interface: str,
        callback: Callable[[str, str, "int | None"], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        _MOCK_PROBES = [
            ("AA:11:22:33:44:01", "HomeNetwork",       -52),
            ("AA:11:22:33:44:02", "CoffeeShop_WiFi",   -68),
            ("AA:11:22:33:44:03", "",                   -74),
            ("AA:11:22:33:44:04", "Corp_SSID",         -61),
            ("AA:11:22:33:44:05", "AndroidAP_7F3B",    -80),
            ("AA:11:22:33:44:06", "HomeNetwork",        -55),
            ("AA:11:22:33:44:07", "FBI_Surveillance",  -70),
            ("AA:11:22:33:44:08", "",                   -85),
        ]
        i = 0
        while not stop_flag():
            mac, ssid, rssi = _MOCK_PROBES[i % len(_MOCK_PROBES)]
            callback(mac, ssid, rssi)
            time.sleep(0.01)
            i += 1

    def sniff_packets(
        self,
        interface: str,
        on_tick: "Callable[[int, int], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        _MOCK_TICKS = [
            (1, 12), (1, 18), (1, 9), (6, 34), (6, 41), (6, 28),
            (11, 7), (11, 15), (11, 11),
        ]
        for ch, cnt in _MOCK_TICKS:
            if stop_flag():
                return
            on_tick(ch, cnt)
            time.sleep(0.01)

    def sniff_beacons(
        self,
        interface: str,
        on_beacon: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
        timeout: float | None = None,
    ) -> None:
        deadline = time.monotonic() + timeout if timeout is not None else None
        while not stop_flag() and (deadline is None or time.monotonic() < deadline):
            for ap in _MOCK_APS:
                if stop_flag() or (deadline is not None and time.monotonic() >= deadline):
                    return
                on_beacon({
                    "ssid": ap["ssid"],
                    "bssid": ap["bssid"],
                    "channel": ap["channel"],
                    "rssi": ap["rssi"] + random.randint(-5, 5),
                })
                time.sleep(0.005)

    @contextmanager
    def beacon_capture_session(
        self,
        interface: str,
        on_beacon: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> Iterator[Callable[[float | None], None]]:
        def capture_window(timeout: float | None) -> None:
            self.sniff_beacons(interface, on_beacon, stop_flag, timeout=timeout)

        yield capture_window

    def sniff_eapol(
        self,
        interface: str,
        on_frame: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        _MOCK_EAPOL = [
            {"bssid": "AA:BB:CC:DD:EE:01", "client_mac": "11:22:33:44:55:01", "msg_num": 1, "channel": 6},
            {"bssid": "AA:BB:CC:DD:EE:01", "client_mac": "11:22:33:44:55:01", "msg_num": 2, "channel": 6},
            {"bssid": "AA:BB:CC:DD:EE:02", "client_mac": "11:22:33:44:55:02", "msg_num": 1, "channel": 1},
            {"bssid": "AA:BB:CC:DD:EE:01", "client_mac": "11:22:33:44:55:01", "msg_num": 3, "channel": 6},
            {"bssid": "AA:BB:CC:DD:EE:01", "client_mac": "11:22:33:44:55:01", "msg_num": 4, "channel": 6},
        ]
        for frame in _MOCK_EAPOL:
            on_frame(frame)
            if stop_flag():
                return

    def inject_eapol_msg1(
        self,
        interface: str,
        bssid: str,
        client_mac: str,
        channel: int,
    ) -> None:
        pass  # no-op in mock

    def sniff_pwnagotchi(
        self,
        interface: str,
        on_peer: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        for peer in _MOCK_PWNAGOTCHI_PEERS:
            if stop_flag():
                return
            on_peer(dict(peer))
            time.sleep(0.01)

    def monitor_iface(self) -> "str | None":
        return "wlan0mon"

    def interfaces(self) -> list[dict]:
        return [
            {"name": name, "mode": mode, "usb": name == "wlan1"}
            for name, mode in self._iface_modes.items()
        ]

    def is_usb_dongle_iface(self, interface: str) -> bool:
        return interface == "wlan0mon"

    def nexmon_fw_active(self) -> bool:
        return self._nexmon_fw_active

    def nexmon_activation_pending_reboot(self) -> bool:
        # The mock has no process boundary to reboot across — Activate
        # takes effect immediately here. Always False; see RealWifiHAL for
        # the real reboot-gating logic this models.
        return False

    def nexmon_activate_firmware(self) -> None:
        self._nexmon_fw_active = True

    def nexmon_restore_firmware(self) -> None:
        self._nexmon_fw_active = False
        self._nexmon_monitor_active = False

    def nexmon_active(self) -> bool:
        return self._nexmon_monitor_active

    def nexmon_swap(self, enable: bool) -> None:
        if not self._nexmon_fw_active:
            raise FlintHWUnavailableError(
                "nexmon firmware not active — activate it and reboot before toggling monitor mode"
            )
        if enable:
            # Mirror RealWifiHAL: a monitor session requires the radio on.
            self._enabled = True
        self._nexmon_monitor_active = enable

    def nexmon_last_rssi_mac(self) -> tuple[int | None, str | None]:
        if not self._nexmon_monitor_active:
            return None, None
        # Draws from the same _MOCK_APS pool sniff_beacons() uses, so a
        # consumer correlating this MAC against an already-discovered AP
        # (the real IOCTL's rssi/mac pair is a single global, matched by
        # MAC — see RealWifiHAL.nexmon_last_rssi_mac) gets a believable hit
        # instead of always missing against unrelated mock MACs.
        ap = random.choice(_MOCK_APS)
        rssi = ap["rssi"] + random.randint(-5, 5)
        return rssi, ap["bssid"]

    def nexmon_set_channel(self, channel: int) -> None:
        if not self._nexmon_monitor_active:
            raise FlintHWUnavailableError("nexmon monitor mode not active — enable it before setting a channel")
        self._nexmon_channel = channel
