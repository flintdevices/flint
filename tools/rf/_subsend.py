"""Transmit rules for .sub files: what goes on air, or why it can't (no hardware).

* RAW: sent exactly as stored, one pass. A REC/STOP recording already holds the repeats.
* Any registered protocol key (tools/rf/protocols.py): encoded frame repeated REPEATS
  times, for reliability over a noisy RF link (Flipper itself repeats 3x; flint repeats
  more since a single dropped frame means a failed send with no visible feedback loop).
* Everything else (unknown protocols, FSK or custom presets) is blocked with a reason
  the UI shows as is. The CC1101 HAL is OOK-only today.
"""
from __future__ import annotations

from flint.core.i18n import N_, tr
from tools.rf import protocols
from tools.rf._subfile import SubFile

REPEATS = 10
REASON_FSK = N_("FSK remote: flint can't send it yet.")
REASON_CUSTOM = N_("Custom radio preset: can't send it yet.")
REASON_EMPTY = N_("This recording is empty.")
_REASON_PROTOCOL = N_("Protocol not supported yet: {protocol}")


def signal_for(sub: SubFile) -> tuple[dict | None, str | None]:
    """(HAL signal dict, None) when sendable, else (None, user-facing reason)."""
    if "Custom" in sub.preset:
        return None, tr(REASON_CUSTOM)
    if "Ook" not in sub.preset:
        return None, tr(REASON_FSK)
    if sub.is_raw:
        if not sub.raw:
            return None, tr(REASON_EMPTY)
        data = " ".join(str(d) for d in sub.raw)
    else:
        frame = protocols.encode(sub.protocol, sub.key or 0, sub.bits or 0, sub.te)
        if frame is None:
            return None, tr(_REASON_PROTOCOL).format(protocol=sub.protocol)
        data = " ".join([frame] * REPEATS)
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
