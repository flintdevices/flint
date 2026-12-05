"""Pluggable per-cap power strategies, composed from Cap-Bus primitives.

These classes hold no driver imports — they take LinuxGpioPort / Ext5vPort
(real or mock) and an optional antenna controller, so they work identically
under test and on hardware. The concrete strategy is selected per board by
the profile's `power_strategy` key (Sub-project 3).
"""
from __future__ import annotations

import time
from typing import Any

from flint.hal.ports import Ext5vPort, LinuxGpioPort

# Measured on a real CardputerZero + Cap-LoRa-1262 (2026-12-05): the PI4IOE
# antenna switch NAKs I2C for ~20-25 ms after EXT5V turns on (rail/regulator
# settle); 0.005s failed, 0.025s cumulative passed. 50ms leaves margin.
_ANTENNA_I2C_SETTLE_S = 0.05


class Ext5vOnlyPower:
    """Baseline: just the EXT5V rail (no dedicated POWER_EN line)."""

    def __init__(self, ext5v: Ext5vPort) -> None:
        self._ext5v = ext5v

    def enable(self) -> None:
        self._ext5v.enable()

    def disable(self, preserve_shared_bus: bool = True) -> None:
        if not preserve_shared_bus:
            self._ext5v.disable()


class Cc1101NfcPower:
    """CC1101 / NFC cap: GPIO26 POWER_EN high + EXT5V.

    GPIO26 gates the Cap's 3.3 V rail *including the CC1101 SPI pins* and is
    shared with the LCD, so teardown retains it unless explicitly powering down.
    """

    def __init__(self, gpio: LinuxGpioPort, ext5v: Ext5vPort, power_en_offset: int = 26) -> None:
        self._gpio = gpio
        self._ext5v = ext5v
        self._power_en = power_en_offset

    def enable(self) -> None:
        self._ext5v.enable()
        self._gpio.request_output(self._power_en, True)

    def disable(self, preserve_shared_bus: bool = True) -> None:
        if preserve_shared_bus:
            return
        self._gpio.set_value(self._power_en, False)
        self._gpio.release(self._power_en)
        self._ext5v.disable()


class LoraPower:
    """LoRa cap: EXT5V + an optional antenna controller (PI4IOE, added in SP3)."""

    def __init__(self, ext5v: Ext5vPort, antenna: Any = None) -> None:
        self._ext5v = ext5v
        self._antenna = antenna

    def enable(self) -> None:
        was_enabled = self._ext5v.is_enabled()
        self._ext5v.enable()
        if self._antenna is not None:
            if not was_enabled:
                time.sleep(_ANTENNA_I2C_SETTLE_S)
            self._antenna.setup()

    def disable(self, preserve_shared_bus: bool = True) -> None:
        if self._antenna is not None:
            self._antenna.teardown()
        if not preserve_shared_bus:
            self._ext5v.disable()


def make_power_strategy(
    kind: str,
    *,
    gpio: LinuxGpioPort,
    ext5v: Ext5vPort,
    antenna: Any = None,
    power_en_offset: int = 26,
) -> "Ext5vOnlyPower | Cc1101NfcPower | LoraPower":
    if kind == "cc1101_nfc":
        return Cc1101NfcPower(gpio, ext5v, power_en_offset=power_en_offset)
    if kind == "lora":
        return LoraPower(ext5v, antenna=antenna)
    if kind == "ext5v_only":
        return Ext5vOnlyPower(ext5v)
    raise ValueError(f"unknown power strategy: {kind!r}")
