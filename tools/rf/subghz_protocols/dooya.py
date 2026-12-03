"""Dooya: 40-bit fixed code used by curtain/blind motor remotes. Each bit is
(HIGH, LOW), "0" = (short, long), "1" = (long, short) — same convention as
Linear — preceded by a header whose LOW length redundantly encodes the
LSB (unused for decode here) and a start-bit pair (HIGH 13x short, LOW 2x
long). Like Linear, the real frame's trailing gap only appears because a
repeated transmission's next header LOW merges with the last bit's LOW;
encode_dooya reproduces that merged gap directly (long enough to clear the
decoder's end-of-frame threshold) so a single encoded frame decodes on its
own, matching the spirit of Linear's sync-gap handling in this package.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_DOOYA_TE_SHORT, _DOOYA_TE_LONG, _DOOYA_TE_DELTA = 366, 733, 120
_DOOYA_BITS = 40
_DOOYA_HEADER_CENTER = _DOOYA_TE_LONG * 12
_DOOYA_HEADER_TOL = _DOOYA_TE_DELTA * 20
_DOOYA_START_HIGH_CENTER = _DOOYA_TE_SHORT * 13
_DOOYA_START_HIGH_TOL = _DOOYA_TE_DELTA * 5
_DOOYA_START_LOW_CENTER = _DOOYA_TE_LONG * 2
_DOOYA_START_LOW_TOL = _DOOYA_TE_DELTA * 3
_DOOYA_GAP_THRESHOLD = _DOOYA_TE_LONG * 4


def decode_dooya(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - _DOOYA_HEADER_CENTER) >= _DOOYA_HEADER_TOL:
            continue
        idx = start + 1
        if idx >= n or parts[idx] <= 0 or abs(parts[idx] - _DOOYA_START_HIGH_CENTER) >= _DOOYA_START_HIGH_TOL:
            continue
        idx += 1
        if idx >= n or parts[idx] >= 0 or abs(-parts[idx] - _DOOYA_START_LOW_CENTER) >= _DOOYA_START_LOW_TOL:
            continue
        idx += 1

        value = 0
        count = 0
        ok = True
        while True:
            if idx + 1 >= n:
                ok = False
                break
            hi, lo = parts[idx], parts[idx + 1]
            if hi <= 0 or lo >= 0:
                ok = False
                break
            lo_abs = -lo
            if lo_abs >= _DOOYA_GAP_THRESHOLD:
                if abs(hi - _DOOYA_TE_SHORT) < _DOOYA_TE_DELTA:
                    bit = 0
                elif abs(hi - _DOOYA_TE_LONG) < _DOOYA_TE_DELTA * 2:
                    bit = 1
                else:
                    ok = False
                    break
                value = (value << 1) | bit
                count += 1
                break
            if abs(hi - _DOOYA_TE_SHORT) < _DOOYA_TE_DELTA and abs(lo_abs - _DOOYA_TE_LONG) < _DOOYA_TE_DELTA * 2:
                bit = 0
            elif abs(hi - _DOOYA_TE_LONG) < _DOOYA_TE_DELTA * 2 and abs(lo_abs - _DOOYA_TE_SHORT) < _DOOYA_TE_DELTA:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 2

        if ok and count == _DOOYA_BITS:
            return {"protocol": "Dooya", "key": value, "bit_len": _DOOYA_BITS, "te": _DOOYA_TE_SHORT}
    return None


def encode_dooya(key: int, bits: int = _DOOYA_BITS, te: int = 366) -> str | None:
    if bits != _DOOYA_BITS:
        return None
    te = te or _DOOYA_TE_SHORT
    te_long = te * 2
    header = -(te_long * 13) if (key & 1) else -(te_long * 12 + te)
    parts: list[int] = [header, te * 13, -(te_long * 2)]
    for i in range(bits - 1, -1, -1):
        bit = (key >> i) & 1
        if i == 0:
            parts += [te_long, -(te_long * 6)] if bit else [te, -(te_long * 6)]
        else:
            parts += [te_long, -te] if bit else [te, -te_long]
    return " ".join(str(p) for p in parts)
