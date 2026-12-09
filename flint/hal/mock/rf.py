import time
from typing import Callable

from flint.hal.ports import RfPort

_MOCK_SIGNAL: dict = {
    "freq_hz": 433920000,
    "protocol": "RcSwitch",
    "preset": "1",
    "key": 0xA1B2C3,
    "bit_len": 24,
    "te": 350,
    "data": "350 -1050 350 -1050 1050 -350 350 -1050 1050 -350 1050 -350",
    "manufacturer": "Unknown",
}

_PRESET_SIGNAL_NAME = {"ook": "FuriHalSubGhzPresetOok650Async", "fm238": "FM238", "fm476": "FM476"}

_MOCK_RAW_SIGNAL: dict = {
    "freq_hz": 433920000,
    "protocol": "RAW",
    "preset": "FuriHalSubGhzPresetOok270Async",
    "key": 0,
    # >= tools/rf/subghz.py's _RAW_MIN_PULSES: a plausible unmatched capture,
    # not a short noise burst that the Read screen now filters out.
    "bit_len": 132,
    "te": 270,
    "data": "270 -810 270 -810 810 -270 270 -810 810 -270 810 -270",
    "manufacturer": "Unknown",
}


class MockRfHAL(RfPort):
    def __init__(self) -> None:
        self._receive_call: int = 0

    def capabilities(self) -> dict:
        return {"has_cc1101": True, "has_sdr": False}

    def scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        time.sleep(0.001)
        # Only "sees" a signal near 433.92 MHz — matches _MOCK_SIGNAL's
        # freq_hz. A mock that reports a hit at any requested frequency
        # would hide sweep bugs in callers (see tools/rf/rf_scan.py).
        if abs(freq_mhz - 433.92) < 0.05:
            return 433.92
        return None

    def rssi_at(self, freq_mhz: float) -> float:
        time.sleep(0.001)
        # Deterministic fake spectrum: a peak at 433.92 MHz (matches
        # _MOCK_SIGNAL) falling off to a -95 dBm noise floor with distance.
        distance = abs(freq_mhz - 433.92)
        return max(-95.0, -40.0 - distance * 200.0)

    def receive(self, freq_mhz: float, timeout_s: float = 10.0, preset: str = "ook") -> "dict | None":
        time.sleep(0.001)
        self._receive_call += 1
        if preset != "ook":
            sig = dict(_MOCK_RAW_SIGNAL)
            sig["preset"] = _PRESET_SIGNAL_NAME.get(preset, sig["preset"])
            return sig
        if self._receive_call % 3 == 0:
            return dict(_MOCK_RAW_SIGNAL)
        return dict(_MOCK_SIGNAL)

    def record(
        self,
        freq_mhz: float,
        stop: Callable[[], bool],
        on_pulses: Callable[[list[int]], None],
        max_s: float = 60.0,
        preset: str = "ook",
    ) -> "dict | None":
        pattern = [int(x) for x in _MOCK_SIGNAL["data"].split()] + [-10000]
        out: list[int] = []
        truncated = False
        deadline = time.monotonic() + max_s
        while not stop():
            if time.monotonic() >= deadline:
                truncated = True
                break
            out += pattern
            on_pulses(list(pattern))
            time.sleep(0.01)
        if not out:
            return None
        return {
            "freq_hz": int(freq_mhz * 1e6),
            "protocol": "RAW",
            "preset": _PRESET_SIGNAL_NAME.get(preset, "FuriHalSubGhzPresetOok650Async"),
            "key": 0,
            "bit_len": len(out),
            "te": _MOCK_SIGNAL["te"],
            "data": " ".join(str(d) for d in out),
            "manufacturer": "Unknown",
            "truncated": truncated,
        }

    def transmit(self, signal: dict, freq_mhz: float) -> None:
        time.sleep(0.001)
