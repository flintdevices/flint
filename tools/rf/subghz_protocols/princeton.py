"""Princeton (EV1527) — 24-bit fixed code, the original MVP (issue #117).
Kept exactly as shipped: te is measured from the sync pulse itself, unlike
every other protocol in this package, and "Princeton (EV1527)" is the
display string already relied on by rf_scan.py, rf_signal_gen.py,
rf_bruteforce.py and their tests — do not change it.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_BIT_LEN = 24
_SYNC_LOW_UNITS = 31
_SYNC_RATIO_MIN = 20.0  # generous tolerance around the nominal 31x sync gap
_SYNC_RATIO_MAX = 42.0


def decode_princeton(data: str) -> dict | None:
    """Decode a space-separated signed-microsecond timing string (flint's
    signal["data"] format — positive=high, negative=low) as a Princeton/
    EV1527 24-bit fixed code. Returns None if no valid sync+24-bit pattern
    is found anywhere in the string (so a capture with leading noise or a
    partial repeat before the real sync still decodes).
    """
    parts = _parse(data)
    if parts is None:
        return None

    n = len(parts)
    needed_after_sync = _BIT_LEN * 2
    for start in range(0, n - 1):
        h, low = parts[start], parts[start + 1]
        if h <= 0 or low >= 0:
            continue
        ratio = -low / h
        if not (_SYNC_RATIO_MIN <= ratio <= _SYNC_RATIO_MAX):
            continue

        te = h
        bits_start = start + 2
        if bits_start + needed_after_sync > n:
            continue

        value = 0
        ok = True
        for i in range(_BIT_LEN):
            bh = parts[bits_start + i * 2]
            bl = parts[bits_start + i * 2 + 1]
            if bh <= 0 or bl >= 0:
                ok = False
                break
            bh_units = round(bh / te)
            bl_units = round(-bl / te)
            if (bh_units, bl_units) == (1, 3):
                bit = 0
            elif (bh_units, bl_units) == (3, 1):
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit

        if ok:
            return {
                "protocol": "Princeton (EV1527)",
                "key": value,
                "bit_len": _BIT_LEN,
                "te": te,
            }

    return None


def encode_princeton(key: int, te: int = 350) -> str:
    """Build the timing string for a Princeton/EV1527 24-bit fixed code —
    the inverse of decode_princeton(). Used both by tests and by
    tools/rf/rf_signal_gen.py (#119) to construct a payload for
    hal.rf_transmit().
    """
    parts: list[int] = [te, -te * _SYNC_LOW_UNITS]
    for i in range(_BIT_LEN - 1, -1, -1):
        bit = (key >> i) & 1
        if bit:
            parts += [te * 3, -te]
        else:
            parts += [te, -te * 3]
    return " ".join(str(p) for p in parts)


def _encode_princeton_entry(key: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_LEN):
        return None
    return encode_princeton(key, te or 350)
