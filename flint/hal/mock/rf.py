import time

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

_MOCK_RAW_SIGNAL: dict = {
    "freq_hz": 433920000,
    "protocol": "RAW",
    "preset": "FuriHalSubGhzPresetOok270Async",
    "key": 0,
    "bit_len": 48,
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

    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> "dict | None":
        time.sleep(0.001)
        self._receive_call += 1
        if self._receive_call % 3 == 0:
            return dict(_MOCK_RAW_SIGNAL)
        return dict(_MOCK_SIGNAL)

    def transmit(self, signal: dict, freq_mhz: float) -> None:
        time.sleep(0.001)
