from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from typing import Callable

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import SysPort

class RealSysHAL(SysPort):
    def __init__(self) -> None:
        self._prev_cpu: tuple[int, int] | None = None
        self._prev_net: dict[str, tuple[int, int, float]] = {}
        self._lock = threading.Lock()
    def exec(self, argv: list[str]) -> tuple[int, str]:
        if not argv:
            return (-1, "")
        try:
            result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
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
        try:
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        except Exception:
            return -1

        def _kill_group() -> None:
            # Some captured binaries (airodump-ng's own channel-hopper) fork
            # a child that keeps our stdout pipe open after proc itself
            # dies — proc.kill() alone then never produces EOF, hanging the
            # read loop below forever. start_new_session=True put the whole
            # tree in its own process group, so signal that instead.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        done = threading.Event()

        def _monitor() -> None:
            while not done.wait(0.05):
                if stop_flag() and proc.poll() is None:
                    _kill_group()
                    return

        monitor = threading.Thread(target=_monitor, daemon=True)
        monitor.start()
        try:
            assert proc.stdout is not None
            for line in iter(proc.stdout.readline, ""):
                on_line(line)
            proc.wait()
            return proc.returncode
        except Exception:
            if proc.poll() is None:
                _kill_group()
            proc.wait()
            return -1
        finally:
            done.set()
            monitor.join(timeout=0.2)

    def _read_meminfo(self) -> dict[str, int]:
        info: dict[str, int] = {}
        try:
            with open("/proc/meminfo") as fh:
                for line in fh:
                    parts = line.split()
                    if len(parts) >= 2:
                        info[parts[0].rstrip(":")] = int(parts[1])
        except (OSError, ValueError):
            pass
        return info

    def memory_mb(self) -> int:
        info = self._read_meminfo()
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        return (total - avail) // 1024

    def mem_total_mb(self) -> int:
        info = self._read_meminfo()
        return info.get("MemTotal", 0) // 1024

    def cpu_percent(self) -> float:
        try:
            with open("/proc/stat") as fh:
                parts = fh.readline().split()
            values = [int(v) for v in parts[1:8]]
            idle = values[3] + values[4]
            total = sum(values)
        except (OSError, ValueError, IndexError):
            return 0.0
        with self._lock:
            if self._prev_cpu is None:
                self._prev_cpu = (idle, total)
                return 0.0
            prev_idle, prev_total = self._prev_cpu
            self._prev_cpu = (idle, total)
        d_total = total - prev_total
        if d_total == 0:
            return 0.0
        return round((1.0 - (idle - prev_idle) / d_total) * 100, 1)

    def net_interfaces(self) -> list[str]:
        result = []
        try:
            with open("/proc/net/dev") as fh:
                for line in fh:
                    if ":" not in line:
                        continue
                    iface = line.split(":")[0].strip()
                    if iface != "lo":
                        result.append(iface)
        except OSError:
            pass
        return result

    def temp_celsius(self) -> float:
        try:
            with open("/sys/class/thermal/thermal_zone0/temp") as fh:
                return int(fh.read().strip()) / 1000.0
        except (OSError, ValueError):
            return 0.0

    def disk_gb(self) -> tuple[float, float, float]:
        try:
            import os
            st = os.statvfs("/")
            total = st.f_blocks * st.f_frsize
            free = st.f_bfree * st.f_frsize
            used = total - free
            return (round(used / 1e9, 1), round(free / 1e9, 1), round(total / 1e9, 1))
        except OSError:
            return (0.0, 0.0, 0.0)

    def uptime_seconds(self) -> int:
        try:
            with open("/proc/uptime") as fh:
                return int(float(fh.read().split()[0]))
        except (OSError, ValueError):
            return 0

    def load_avg(self) -> float:
        try:
            with open("/proc/loadavg") as fh:
                return float(fh.read().split()[0])
        except (OSError, ValueError):
            return 0.0

    def net_rates(self) -> dict[str, tuple[int, int]]:
        current: dict[str, tuple[int, int, float]] = {}
        try:
            with open("/proc/net/dev") as fh:
                for line in fh:
                    if ":" not in line:
                        continue
                    iface, rest = line.split(":", 1)
                    iface = iface.strip()
                    if iface == "lo":
                        continue
                    parts = rest.split()
                    if len(parts) >= 9:
                        current[iface] = (int(parts[0]), int(parts[8]), time.monotonic())
        except (OSError, ValueError):
            pass

        rates: dict[str, tuple[int, int]] = {}
        with self._lock:
            prev_net = self._prev_net
            self._prev_net = current
        for iface, (rx, tx, ts) in current.items():
            if iface in prev_net:
                prx, ptx, pts = prev_net[iface]
                dt = max(0.1, ts - pts)
                rates[iface] = (int((rx - prx) / dt), int((tx - ptx) / dt))
            else:
                rates[iface] = (0, 0)
        return rates

    def battery_percent(self) -> int:
        try:
            from pathlib import Path
            for p in Path("/sys/class/power_supply").iterdir():
                if (p / "type").exists() and (p / "type").read_text().strip() == "Battery":
                    cap = p / "capacity"
                    if cap.exists():
                        return int(cap.read_text().strip())
        except (OSError, ValueError):
            pass
        return -1

    def battery_voltage_mv(self) -> int:
        try:
            from pathlib import Path
            for p in Path("/sys/class/power_supply").iterdir():
                if (p / "type").exists() and (p / "type").read_text().strip() == "Battery":
                    volt = p / "voltage_now"
                    if volt.exists():
                        return int(volt.read_text().strip()) // 1000
        except (OSError, ValueError):
            pass
        return -1

    def battery_charging(self) -> bool:
        try:
            from pathlib import Path
            for p in Path("/sys/class/power_supply").iterdir():
                if (p / "type").exists() and (p / "type").read_text().strip() == "Battery":
                    status = p / "status"
                    if status.exists():
                        return status.read_text().strip() in ("Charging", "Full")
        except OSError:
            pass
        return False

    def sd_disk_gb(self) -> "tuple[float, float, float] | None":
        import os
        candidates = ("/media/sd", "/mnt/sd", "/sdcard", "/media/mmcblk0p1", "/mnt/sdcard")
        for mount in candidates:
            try:
                st = os.statvfs(mount)
                total = st.f_blocks * st.f_frsize
                free = st.f_bfree * st.f_frsize
                if total > 0:
                    used = total - free
                    return (round(used / 1e9, 1), round(free / 1e9, 1), round(total / 1e9, 1))
            except OSError:
                pass
        return None

    def backlight(self, level: int) -> None:
        level = max(0, min(100, level))
        try:
            with open("/sys/class/backlight/backlight/brightness", "w") as fh:
                fh.write(str(level))
        except OSError:
            pass

    def reboot(self) -> None:
        code, out = self.exec(["systemctl", "reboot"])
        if code != 0:
            raise FlintHWUnavailableError(f"reboot failed: {out.strip()}")

    def iface_ips(self) -> list[tuple[str, str]]:
        results: list[tuple[str, str]] = []
        try:
            proc = subprocess.run(
                ["ip", "-4", "addr", "show"],
                capture_output=True, text=True, timeout=3,
            )
            iface: str | None = None
            for line in proc.stdout.splitlines():
                stripped = line.strip()
                if not line.startswith(" ") and ":" in stripped:
                    parts = stripped.split(":")
                    if len(parts) >= 2:
                        iface = parts[1].strip()
                elif stripped.startswith("inet ") and iface and iface != "lo":
                    addr = stripped.split()[1].split("/")[0]
                    results.append((iface, addr))
        except Exception:
            pass
        return results
