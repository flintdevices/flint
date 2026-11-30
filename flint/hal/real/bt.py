from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Callable

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import BtPort

ExecFn = Callable[[list[str]], tuple[int, str]]


class RealBtHAL(BtPort):
    def __init__(self, exec_fn: ExecFn | None = None, hci_dev: str = "hci0") -> None:
        self._exec = exec_fn
        self._hci_dev = hci_dev

    def _hci_cmd(self, *args: str) -> None:
        argv = ["sudo", "hcitool", "-i", self._hci_dev, "cmd"] + list(args)
        if self._exec is not None:
            try:
                code, out = self._exec(argv)
            except Exception as e:
                raise FlintHWUnavailableError(
                    f"hcitool cmd failed on {self._hci_dev}"
                ) from e
            if code != 0:
                raise FlintHWUnavailableError(
                    f"hcitool cmd failed on {self._hci_dev}: {out.strip()}"
                )
            return
        try:
            subprocess.run(
                argv,
                capture_output=True,
                timeout=5,
            )
        except FileNotFoundError as e:
            raise FlintHWUnavailableError(
                "hcitool not found — install bluez: sudo apt install bluez"
            ) from e
        except subprocess.TimeoutExpired as e:
            raise FlintHWUnavailableError(
                f"hcitool cmd timed out on {self._hci_dev}"
            ) from e

    def scan(self) -> list[dict]:
        # timeout(1) sends SIGINT after 4s so hcitool flushes its output cleanly.
        argv = ["sudo", "timeout", "-s", "INT", "4", "hcitool", "-i", self._hci_dev, "lescan", "--passive"]
        if self._exec is not None:
            try:
                _code, raw = self._exec(argv)
            except Exception as e:
                raise FlintHWUnavailableError(f"hcitool lescan failed on {self._hci_dev}") from e
        else:
            try:
                proc = subprocess.run(argv, capture_output=True, text=True, timeout=6)
                raw = proc.stdout
            except FileNotFoundError as e:
                raise FlintHWUnavailableError(
                    "hcitool not found — install bluez: sudo apt install bluez"
                ) from e
            except subprocess.TimeoutExpired as e:
                stdout = e.stdout
                raw = stdout if isinstance(stdout, str) else (stdout.decode("utf-8", errors="replace") if stdout else "")

        devices: list[dict] = []
        seen: set[str] = set()
        for line in raw.splitlines():
            m = re.match(r"([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})\s+(.*)", line.strip())
            if m:
                addr = m.group(1).upper()
                name = m.group(2).strip()
                if addr not in seen:
                    seen.add(addr)
                    devices.append({
                        "addr": addr,
                        "name": "" if name == "(unknown)" else name,
                        "rssi": -99,  # hcitool lescan does not expose RSSI
                        "type": "BLE",
                    })
        return devices

    def advertise(self, name: str) -> None:
        name_b = name.encode("utf-8")[:29]
        adv = bytearray([0x02, 0x01, 0x06])
        adv += bytes([len(name_b) + 1, 0x09]) + name_b  # AD type 0x09: Complete Local Name

        data = list(adv)
        data_len = len(data)
        while len(data) < 31:
            data.append(0x00)
        data_hex = [f"{b:02X}" for b in data]

        self._hci_cmd("0x08", "0x000a", "00")
        self._hci_cmd(
            "0x08", "0x0006",
            "A0", "00",
            "A0", "00",
            "00",  # ADV_IND (connectable undirected)
            "00",  # own address type: public
            "00",
            "00", "00", "00", "00", "00", "00",
            "07",
            "00",
        )
        self._hci_cmd("0x08", "0x0008", f"{data_len:02X}", *data_hex)
        self._hci_cmd("0x08", "0x000a", "01")

    def stop_advertise(self) -> None:
        self._hci_cmd("0x08", "0x000a", "00")

    def findmy_advertise(self, payload: bytes, mac: str, interval_ms: int = 2000) -> None:
        mac_parts = mac.upper().split(":")
        if len(mac_parts) != 6 or any(len(p) != 2 for p in mac_parts):
            raise FlintHWUnavailableError(f"Invalid MAC address: {mac!r}")

        # BT spec: interval units are 0.625 ms, valid range 0x0020–0x4000
        interval_units = max(0x0020, min(0x4000, round(interval_ms / 0.625)))
        iv_lo = f"{interval_units & 0xFF:02X}"
        iv_hi = f"{(interval_units >> 8) & 0xFF:02X}"

        data = list(payload[:31])
        data_len = len(data)
        while len(data) < 31:
            data.append(0x00)
        data_hex = [f"{b:02X}" for b in data]

        self._hci_cmd("0x08", "0x000a", "00")
        self._hci_cmd("0x08", "0x0005", *mac_parts)
        self._hci_cmd(
            "0x08", "0x0006",
            iv_lo, iv_hi,
            iv_lo, iv_hi,
            "03",  # ADV_NONCONN_IND (non-connectable undirected)
            "01",  # own address type: random
            "00",
            "00", "00", "00", "00", "00", "00",
            "07",
            "00",
        )
        self._hci_cmd("0x08", "0x0008", f"{data_len:02X}", *data_hex)
        self._hci_cmd("0x08", "0x000a", "01")

    def findmy_stop(self) -> None:
        self._hci_cmd("0x08", "0x000a", "00")

    def adv_once(self, adv_bytes: bytes, connectable: bool = False) -> None:
        mac = list(os.urandom(6))
        mac[0] |= 0xC0  # static random MAC: top two bits must be 11
        mac_args = [f"{b:02X}" for b in mac]

        data = list(adv_bytes[:31])
        data_len = len(data)
        while len(data) < 31:
            data.append(0x00)
        data_hex = [f"{b:02X}" for b in data]

        adv_type = "00" if connectable else "03"

        self._hci_cmd("0x08", "0x000a", "00")
        try:
            self._hci_cmd("0x08", "0x0005", *mac_args)
            self._hci_cmd(
                "0x08", "0x0006",
                "20", "00",
                "20", "00",
                adv_type,
                "01",
                "00",
                "00", "00", "00", "00", "00", "00",
                "07",
                "00",
            )
            self._hci_cmd("0x08", "0x0008", f"{data_len:02X}", *data_hex)
            self._hci_cmd("0x08", "0x000a", "01")
            time.sleep(0.1)
        finally:
            self._hci_cmd("0x08", "0x000a", "00")
