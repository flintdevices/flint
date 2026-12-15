"""Small helpers shared by the RF tool screens' visual layer (no drawing here)."""
from __future__ import annotations

import time

from flint.core.i18n import tr


def anim_phase(period_s: float = 1.4) -> float:
    """0..1 animation phase from the wall clock — never from sleep() in render()."""
    return (time.monotonic() % period_s) / period_s


def durations_of(signal: dict) -> list[int]:
    """Signed-µs pulse list from a captured signal's timing string."""
    try:
        return [int(p) for p in str(signal.get("data", "")).split()]
    except ValueError:
        return []


def protocol_label(signal: dict) -> str:
    proto = str(signal.get("protocol", "RAW"))
    return tr("Unknown (raw)") if proto == "RAW" else proto


def signal_detail(signal: dict) -> str:
    """One compact line: key · pulses · base pulse width."""
    parts = []
    if signal.get("key"):
        parts.append(tr("Key 0x{key:X}").format(key=signal["key"]))
    n = len(durations_of(signal))
    parts.append(tr("{n} pulses").format(n=n))
    if signal.get("te"):
        parts.append(tr("{te}us").format(te=signal["te"]))
    return "  ".join(parts)


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def fit(font, text: str, width: int) -> str:
    """Clip text so it fits `width` pixels in a monospace `font`."""
    return clip(text, max(1, int(width // max(1.0, font.getlength("M")))))
