import subprocess
import random
import time
from pathlib import Path

_MOCK_SLEEP_BINARIES = {
    "aireplay-ng",
    "mdk4",
    "airodump-ng",
    "hcxdumptool",
    "tshark",
    "hostapd",
    "dnsmasq",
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

    def iface_ips(self) -> list[tuple[str, str]]:
        return [
            ("eth0", "192.168.1.10"),
            ("wlan0", "10.0.0.5"),
        ]
