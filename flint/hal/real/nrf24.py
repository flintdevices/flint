"""nRF24L01+ (MouseJack) real-hardware fallback.

No nRF24L01+ driver exists yet (requires a confirmed SPI/GPIO pinmap — see
ADR backlog, issue #117 track b). Until then, real assembly must not hand
out `MockNrf24HAL`'s simulated targets on real hardware: that silently
fabricates scan results and injection "success" for an offensive tool.

`UnavailableNrf24HAL` is the honest real-hardware stand-in: it reports the
capability as absent so callers can show an explicit unavailable state, and
raises `FlintHWUnavailableError` if a caller tries to use it anyway.
"""
from __future__ import annotations

from typing import Callable

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import Nrf24Port

_UNAVAILABLE_MSG = "nRF24L01+ not wired on this board — no real driver yet"


class UnavailableNrf24HAL(Nrf24Port):
    def capabilities(self) -> dict:
        return {"has_nrf24": False}

    def scan(
        self,
        on_target: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        raise FlintHWUnavailableError(_UNAVAILABLE_MSG)

    def inject(self, target: dict, text: str) -> None:
        raise FlintHWUnavailableError(_UNAVAILABLE_MSG)
