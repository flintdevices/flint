import subprocess
import random


class MockSysHAL:
    def exec(self, argv: list[str]) -> tuple[int, str]:
        if not argv:
            return (-1, "")
        try:
            result = subprocess.run(
                argv, capture_output=True, text=True, timeout=10
            )
            return (result.returncode, result.stdout + result.stderr)
        except Exception as e:
            return (-1, str(e))

    def memory_mb(self) -> int:
        return random.randint(200, 400)

    def cpu_percent(self) -> float:
        return round(random.uniform(5.0, 40.0), 1)

    def net_interfaces(self) -> list[str]:
        try:
            with open("/proc/net/dev") as f:
                lines = f.readlines()[2:]  # skip 2 header lines
            names = [line.split(":")[0].strip() for line in lines if ":" in line]
            return [n for n in names if n != "lo"]
        except OSError:
            return ["eth0", "wlan0", "wlan0mon"]
