"""Real RF HAL — delegates to rtl_433 (RX) and rpitx / YardStick One (TX) via sys_exec.

On Cardputer/RPi: rtl_433 reads from RTL-SDR dongle or CC1101 via SPI.
Transmission requires YardStick One (ykush/rfcat) or rpitx on RPi GPIO.

NOTE: This is a first-pass stub. Full implementation requires hardware validation.
"""
from __future__ import annotations

class RealRfHAL:
    def __init__(self, exec_fn) -> None:
        self._exec = exec_fn

    def capabilities(self) -> dict:
        rc_rtl, _ = self._exec(["which", "rtl_433"])
        rc_rfcat, _ = self._exec(["which", "rfcat"])
        return {
            "has_cc1101": False,           # SPI CC1101 not yet wired on Linux target
            "has_sdr": rc_rtl == 0,
        }

    def scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        # rtl_433 frequency-hopping scan — not yet implemented for real hardware
        raise NotImplementedError("rf_scan_freq not yet implemented for real hardware")

    def receive(self, freq_mhz: float, timeout_s: float = 10.0) -> "dict | None":
        raise NotImplementedError("rf_receive not yet implemented for real hardware")

    def transmit(self, signal: dict, freq_mhz: float) -> None:
        raise NotImplementedError("rf_transmit not yet implemented for real hardware")
