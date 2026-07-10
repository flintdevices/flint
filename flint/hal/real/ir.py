"""RealIrHAL — IR transmit/receive via LIRC2 kernel interface."""
from __future__ import annotations

from flint.hal.real._lirc import lirc_send, lirc_receive
from flint.hal.ports import IrPort


class RealIrHAL(IrPort):
    def __init__(self, tx_dev: str = "/dev/lirc0", rx_dev: str = "/dev/lirc1") -> None:
        self._tx_dev = tx_dev
        self._rx_dev = rx_dev

    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        lirc_send(self._tx_dev, pattern, freq_hz)

    def receive(self, timeout: float) -> dict | None:
        return lirc_receive(self._rx_dev, timeout)
