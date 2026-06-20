import subprocess
import random
import time
from pathlib import Path
from typing import Callable

_MOCK_SLEEP_BINARIES = {
    "aireplay-ng",
    "mdk4",
    "airodump-ng",
    "hcxdumptool",
    "tshark",
    "hostapd",
    "dnsmasq",
}

# Scripted output for binaries that run real hardware — keeps mock isolated from the host.
_MOCK_SPAWN_FIXTURES: dict[str, list[str]] = {
    "nmap": [
        "Starting Nmap 7.94\n",
        "Nmap scan report for 192.168.1.1\n",
        "Host is up (0.001s latency).\n",
        "Nmap done: 1 IP address (1 host up) scanned in 1.23 seconds\n",
    ],
    "airodump-ng": [
        " BSSID              PWR  Beacons  #Data  CH  MB  ENC CIPHER AUTH ESSID\n",
        " AA:BB:CC:DD:EE:FF  -40      10      5   6  54  WPA2 CCMP   PSK  TestNet\n",
        "\n",
        " BSSID              STATION            PWR   Rate    Lost  Frames Probe\n",
        " AA:BB:CC:DD:EE:FF  11:22:33:44:55:66  -50   0 -54      0      3\n",
    ],
    "aireplay-ng": [
        "The interface MAC (wlan0) doesn't match the specified MAC (-a AA:BB:CC:DD:EE:FF).\n",
        "Sending DeAuth (code 7) to broadcast -- BSSID: [AA:BB:CC:DD:EE:FF]\n",
    ],
    "airmon-ng": [
        "PHY\tInterface\tDriver\t\tChipset\n",
        "phy0\twlan0\t\tath9k_htc\tAtheros\n",
    ],
    "aircrack-ng": [
        "Opening /tmp/capture.cap\n",
        "Read 42 packets.\n",
        "   #  BSSID              ESSID    Encryption\n",
        "   1  AA:BB:CC:DD:EE:FF  TestNet  WPA (1 handshake)\n",
        "Choosing first network as target.\n",
        "Passphrase not in dictionary\n",
        "Failed. Next try with more packets. Retry!\n",
    ],
    "mtr": [
        "# mtr --raw 8.8.8.8\n",
        "d 0 8.8.8.8\n",
        "p 0 10\n",
        "p 0 11\n",
        "p 0 9\n",
    ],
    "ping": [
        "PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.\n",
        "64 bytes from 8.8.8.8: icmp_seq=1 ttl=64 time=1.5 ms\n",
        "64 bytes from 8.8.8.8: icmp_seq=2 ttl=64 time=1.6 ms\n",
        "--- 8.8.8.8 ping statistics ---\n",
        "2 packets transmitted, 2 received, 0% packet loss\n",
    ],
    "arp-scan": [
        "Interface: eth0, type: EN10MB, MAC: aa:bb:cc:dd:ee:ff, IPv4: 192.168.1.50\n",
        "192.168.1.1\t00:11:22:33:44:55\tRouter\n",
        "192.168.1.2\t66:77:88:99:aa:bb\tHost\n",
        "2 packets received by filter, 0 packets dropped by kernel\n",
    ],
    "bluetoothctl": [
        "Agent registered\n",
        "[NEW] Device AA:BB:CC:DD:EE:FF TestDevice\n",
        "[CHG] Device AA:BB:CC:DD:EE:FF RSSI: -60\n",
    ],
    "gatttool": [
        "handle: 0x0001, uuid: 00002800-0000-1000-8000-00805f9b34fb, value: 00 18\n",
        "handle: 0x0002, uuid: 00002803-0000-1000-8000-00805f9b34fb, value: 02 03 00 00 2a\n",
    ],
    "iw": [
        "BSS aa:bb:cc:dd:ee:ff (on wlan0)\n",
        "\tSSID: TestNet\n",
        "\tcapability: ESS (0x0431)\n",
    ],
    "nmcli": [
        "wlan0: connected to TestNet\n",
        "\t\"Wireless NIC\"\n",
    ],
}


class MockSysHAL:
    def exec(self, argv: list[str]) -> tuple[int, str]:
        if not argv:
            return (-1, "")
        binary = Path(argv[0]).name
        if binary in _MOCK_SLEEP_BINARIES:
            time.sleep(10)
            return (0, "")
        try:
            result = subprocess.run(
                argv, capture_output=True, text=True, timeout=10
            )
            return (result.returncode, result.stdout + result.stderr)
        except Exception as e:
            return (-1, str(e))

    def spawn(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        stop_flag: Callable[[], bool],
    ) -> int:
        if not argv:
            return -1
        binary = Path(argv[0]).name
        lines = _MOCK_SPAWN_FIXTURES.get(binary)
        if lines is not None:
            for line in lines:
                if stop_flag():
                    return -1
                on_line(line)
            return 0
        # Fall through to real execution for binaries not in the fixture table
        # (e.g. echo, ping on a dev host where the binary is safe to run).
        try:
            result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
            output = result.stdout + result.stderr
            for line in output.splitlines(keepends=True):
                if stop_flag():
                    return -1
                on_line(line)
            return result.returncode
        except Exception:
            return -1

    def memory_mb(self) -> int:
        return random.randint(200, 400)

    def mem_total_mb(self) -> int:
        return 512

    def cpu_percent(self) -> float:
        return round(random.uniform(5.0, 40.0), 1)

    def net_interfaces(self) -> list[str]:
        return ["eth0", "wlan0", "wlan0mon"]

    def temp_celsius(self) -> float:
        return 52.0

    def disk_gb(self) -> tuple[float, float, float]:
        return (14.2, 45.5, 59.7)

    def uptime_seconds(self) -> int:
        return 3661  # 1h 1m 1s

    def load_avg(self) -> float:
        return 0.42

    def net_rates(self) -> dict[str, tuple[int, int]]:
        return {
            "eth0": (1024, 512),
            "wlan0": (2048, 256),
        }

    def battery_percent(self) -> int:
        return 69

    def battery_voltage_mv(self) -> int:
        return 7400

    def battery_charging(self) -> bool:
        return False

    def sd_disk_gb(self) -> tuple[float, float, float] | None:
        return (64.0, 64.0, 128.0)

    def backlight(self, level: int) -> None:
        pass

    def iface_ips(self) -> list[tuple[str, str]]:
        return [
            ("eth0", "192.168.1.10"),
            ("wlan0", "10.0.0.5"),
        ]
