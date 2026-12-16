"""Small helpers shared by the IR tool screens' visual layer (no drawing here)."""
from __future__ import annotations

import struct
import time

from flint.core.i18n import ntr


def anim_phase(period_s: float = 1.4) -> float:
    """0..1 animation phase from the wall clock — never from sleep() in render()."""
    return (time.monotonic() % period_s) / period_s


def durations_of(data: bytes) -> list[int]:
    """Signed-µs pulse list (+mark / -space) from a uint16-BE mark/space pattern."""
    n = len(data) // 2
    if n == 0:
        return []
    vals = struct.unpack(f">{n}H", data[: n * 2])
    return [v if i % 2 == 0 else -v for i, v in enumerate(vals) if v]


def signal_detail(data: bytes, freq: int) -> str:
    """One compact line: carrier · pulse count · total air time."""
    vals = durations_of(data)
    total_ms = sum(abs(v) for v in vals) / 1000
    return ntr(
        "{freq} kHz  {count} pulse  {time} ms",
        "{freq} kHz  {count} pulses  {time} ms",
        len(vals),
    ).format(freq=f"{freq / 1000:g}", count=len(vals), time=f"{total_ms:.0f}")


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"
