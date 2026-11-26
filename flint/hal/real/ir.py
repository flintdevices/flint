"""RealIrHAL — IR transmit/receive via LIRC2 kernel interface."""
from __future__ import annotations

import threading

from flint.hal.real._lirc import find_lirc_device, lirc_receive, lirc_send
from flint.hal.ports import IrPort

_DEFAULT_TX = "/dev/lirc0"
_DEFAULT_RX = "/dev/lirc1"


class RealIrHAL(IrPort):
    """LIRC-backed IR port.

    ``tx_dev`` / ``rx_dev`` default to None: the device nodes are then resolved
    lazily (first send / receive) by asking each /dev/lircN what it can do —
    lirc minors follow driver probe order, so hardcoding them is a guess.
    """

    def __init__(self, tx_dev: str | None = None, rx_dev: str | None = None) -> None:
        self._tx_dev = tx_dev
        self._rx_dev = rx_dev
        self._lock = threading.Lock()

    def _tx_path(self) -> str:
        with self._lock:
            if self._tx_dev is None:
                self._tx_dev = find_lirc_device(tx=True, fallback=_DEFAULT_TX)
            return self._tx_dev

    def _rx_path(self) -> str:
        with self._lock:
            if self._rx_dev is None:
                self._rx_dev = find_lirc_device(tx=False, fallback=_DEFAULT_RX)
            return self._rx_dev

    def send(self, pattern: bytes, freq_hz: int = 38000, duty_cycle: float | None = None) -> None:
        lirc_send(self._tx_path(), pattern, freq_hz, duty_cycle)

    def receive(self, timeout: float) -> dict | None:
        return lirc_receive(self._rx_path(), timeout)
