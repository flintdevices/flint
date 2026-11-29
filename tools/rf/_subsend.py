"""Transmit rules for .sub files: what goes on air, or why it can't (no hardware).

* RAW: sent exactly as stored, one pass. A REC/STOP recording already holds the repeats.
* Princeton 24-bit key: encoded frame repeated PRINCETON_REPEATS times (Flipper's default).
* Everything else (other protocols, FSK or custom presets) is blocked with a reason
  the UI shows as is. The CC1101 HAL is OOK-only today.
"""
from __future__ import annotations

from tools.rf._subfile import SubFile, is_princeton
from tools.rf.protocols import encode_princeton

PRINCETON_REPEATS = 10
REASON_FSK = "This remote uses FSK, which flint can't send yet."
REASON_CUSTOM = "This file uses a custom radio preset flint can't send yet."
REASON_EMPTY = "This recording is empty."
_REASON_PROTOCOL = "Protocol not supported yet: {}"


def signal_for(sub: SubFile) -> tuple[dict | None, str | None]:
    """(HAL signal dict, None) when sendable, else (None, user-facing reason)."""
    if "Custom" in sub.preset:
        return None, REASON_CUSTOM
    if "Ook" not in sub.preset:
        return None, REASON_FSK
    if sub.is_raw:
        if not sub.raw:
            return None, REASON_EMPTY
        data = " ".join(str(d) for d in sub.raw)
    elif is_princeton(sub.protocol) and sub.key is not None and sub.bits in (None, 24):
        frame = encode_princeton(sub.key, te=sub.te or 350)
        data = " ".join([frame] * PRINCETON_REPEATS)
    else:
        return None, _REASON_PROTOCOL.format(sub.protocol)
    return {
        "freq_hz": sub.frequency,
        "protocol": sub.protocol,
        "preset": sub.preset,
        "key": sub.key or 0,
        "bit_len": sub.bits or 0,
        "te": sub.te or 0,
        "data": data,
        "manufacturer": "Unknown",
    }, None
