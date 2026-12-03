"""Legrand: 18-bit fixed code (issue #235, confirmed via real hardware + the
community database — see issue for the motivating 1byone/Legrand .sub that
flint could transmit but not name). Frame shape is unique among the other
protocols in this package: a LOW sync (16x te_short), then the *first* bit
is a lone HIGH pulse (short=0, long=1, no leading LOW — the sync already
supplies it), then 17 more bits each as a normal (LOW, HIGH) pair, same
short/long-swap encoding as the CAME family. Momentum's own decoder also
requires two consecutive identical frames before accepting one (noise
rejection across repeats in a live feed); that's out of scope here since
decode() here works one capture at a time, same simplification already
made for every other protocol in this package.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_LEGRAND_TE_SHORT, _LEGRAND_TE_LONG, _LEGRAND_TE_DELTA = 375, 1125, 150
_LEGRAND_BITS = 18
_LEGRAND_SYNC_LOW = _LEGRAND_TE_SHORT * 16
_LEGRAND_SYNC_TOL = _LEGRAND_TE_DELTA * 8


def decode_legrand(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        low = parts[start]
        if low >= 0 or abs(-low - _LEGRAND_SYNC_LOW) >= _LEGRAND_SYNC_TOL:
            continue
        idx = start + 1
        if idx >= n:
            continue
        first_high = parts[idx]
        if first_high <= 0:
            continue
        if abs(first_high - _LEGRAND_TE_SHORT) < _LEGRAND_TE_DELTA:
            value = 0
        elif abs(first_high - _LEGRAND_TE_LONG) < _LEGRAND_TE_DELTA * 3:
            value = 1
        else:
            continue

        count = 1
        idx += 1
        ok = True
        while count < _LEGRAND_BITS:
            if idx + 1 >= n:
                ok = False
                break
            lo, hi = parts[idx], parts[idx + 1]
            if lo >= 0 or hi <= 0:
                ok = False
                break
            lo_abs = -lo
            if abs(lo_abs - _LEGRAND_TE_LONG) < _LEGRAND_TE_DELTA * 3 and abs(hi - _LEGRAND_TE_SHORT) < _LEGRAND_TE_DELTA:
                bit = 0
            elif abs(lo_abs - _LEGRAND_TE_SHORT) < _LEGRAND_TE_DELTA and abs(hi - _LEGRAND_TE_LONG) < _LEGRAND_TE_DELTA * 3:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 2

        if ok and count == _LEGRAND_BITS:
            return {"protocol": "Legrand", "key": value, "bit_len": _LEGRAND_BITS, "te": _LEGRAND_TE_SHORT}
    return None


def encode_legrand(key: int, bits: int = _LEGRAND_BITS, te: int = 375) -> str | None:
    if bits != _LEGRAND_BITS:
        return None
    te = te or _LEGRAND_TE_SHORT
    first_bit = (key >> (bits - 1)) & 1
    parts: list[int] = [-(te * 16), te * 3 if first_bit else te]
    for i in range(bits - 2, -1, -1):
        bit = (key >> i) & 1
        parts += [-te, te * 3] if bit else [-(te * 3), te]
    return " ".join(str(p) for p in parts)
