"""Hormann HSM: 44-bit fixed code used by Hormann garage-door remotes.
Header is a long HIGH start bit (24x short) then a short LOW gap, followed
by 44 bit pairs of (HIGH, LOW): "0" = (short, long), "1" = (long, short).
The real frame carries a fixed bit pattern at known positions (the top 8
bits and the bottom 2 bits are always 1) that Momentum's own decoder uses
to validate a genuine frame boundary — ported here as a header_validator,
same treatment as Holtek's top-nibble check elsewhere in this package.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_HORMANN_TE_SHORT, _HORMANN_TE_LONG, _HORMANN_TE_DELTA = 500, 1000, 200
_HORMANN_BITS = 44
_HORMANN_HEADER_HIGH_CENTER = _HORMANN_TE_SHORT * 24
_HORMANN_HEADER_TOL = _HORMANN_TE_DELTA * 24
_HORMANN_GAP_LOW_CENTER = _HORMANN_TE_SHORT
_HORMANN_GAP_TOL = _HORMANN_TE_DELTA
_HORMANN_END_HIGH_THRESHOLD = _HORMANN_TE_SHORT * 5
_HORMANN_PATTERN_MASK = (0xFF << 36) | 0b11


def decode_hormann(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        hi = parts[start]
        if hi <= 0 or abs(hi - _HORMANN_HEADER_HIGH_CENTER) >= _HORMANN_HEADER_TOL:
            continue
        idx = start + 1
        if idx >= n:
            continue
        lo = parts[idx]
        if lo >= 0 or abs(-lo - _HORMANN_GAP_LOW_CENTER) >= _HORMANN_GAP_TOL:
            continue
        idx += 1

        value = 0
        count = 0
        ok = True
        while count < _HORMANN_BITS:
            if idx + 1 >= n:
                ok = False
                break
            hi2, lo2 = parts[idx], parts[idx + 1]
            if hi2 <= 0 or lo2 >= 0:
                ok = False
                break
            if hi2 >= _HORMANN_END_HIGH_THRESHOLD:
                ok = False
                break
            if abs(hi2 - _HORMANN_TE_SHORT) < _HORMANN_TE_DELTA and abs(-lo2 - _HORMANN_TE_LONG) < _HORMANN_TE_DELTA:
                bit = 0
            elif abs(hi2 - _HORMANN_TE_LONG) < _HORMANN_TE_DELTA and abs(-lo2 - _HORMANN_TE_SHORT) < _HORMANN_TE_DELTA:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 2

        if not ok or count != _HORMANN_BITS:
            continue
        if (value & _HORMANN_PATTERN_MASK) != _HORMANN_PATTERN_MASK:
            continue
        return {"protocol": "Hormann HSM", "key": value, "bit_len": _HORMANN_BITS, "te": _HORMANN_TE_SHORT}
    return None


def encode_hormann(key: int, bits: int = _HORMANN_BITS, te: int = 500) -> str | None:
    if bits != _HORMANN_BITS:
        return None
    te = te or _HORMANN_TE_SHORT
    te_long = te * 2
    parts: list[int] = [te * 24, -te]
    for i in range(bits - 1, -1, -1):
        bit = (key >> i) & 1
        parts += [te_long, -te] if bit else [te, -te_long]
    return " ".join(str(p) for p in parts)
