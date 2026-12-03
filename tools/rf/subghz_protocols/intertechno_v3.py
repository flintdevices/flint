"""Intertechno_V3: 32-bit fixed code used by Intertechno-compatible mains
plug remotes (on/off switches). Each bit is four quarter-symbols (HIGH
short, LOW, HIGH short, LOW): "0" = short/long, "1" = long/short for the
two LOW slots. A header (HIGH short, LOW 38x short) and a sync (HIGH
short, LOW 10x short) precede the data.

Momentum's firmware also supports a 36-bit "dimming" variant with a fixed
always-zero marker bit spliced in at a specific position — that variant
is out of scope here (issue #235): it adds a protocol-specific bit that
cannot round-trip through a plain key/bits/te encode, and the on/off
32-bit frame is what the community database's Intertechno-family remotes
actually use.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_ITV3_TE_SHORT, _ITV3_TE_LONG, _ITV3_TE_DELTA = 275, 1375, 150
_ITV3_BITS = 32
_ITV3_HEADER_CENTER = _ITV3_TE_SHORT * 37
_ITV3_HEADER_TOL = _ITV3_TE_DELTA * 15
_ITV3_SYNC_LOW_CENTER = _ITV3_TE_SHORT * 10
_ITV3_SYNC_LOW_TOL = _ITV3_TE_DELTA * 3


def decode_intertechno_v3(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        lo = parts[start]
        if lo >= 0 or abs(-lo - _ITV3_HEADER_CENTER) >= _ITV3_HEADER_TOL:
            continue
        idx = start + 1
        if idx >= n or parts[idx] <= 0 or abs(parts[idx] - _ITV3_TE_SHORT) >= _ITV3_TE_DELTA:
            continue
        idx += 1
        if idx >= n or parts[idx] >= 0 or abs(-parts[idx] - _ITV3_SYNC_LOW_CENTER) >= _ITV3_SYNC_LOW_TOL:
            continue
        idx += 1

        value = 0
        count = 0
        ok = True
        while count < _ITV3_BITS:
            if idx + 3 >= n:
                ok = False
                break
            h1, l1, h2, l2 = parts[idx], parts[idx + 1], parts[idx + 2], parts[idx + 3]
            if h1 <= 0 or l1 >= 0 or h2 <= 0 or l2 >= 0:
                ok = False
                break
            if abs(h1 - _ITV3_TE_SHORT) >= _ITV3_TE_DELTA or abs(h2 - _ITV3_TE_SHORT) >= _ITV3_TE_DELTA:
                ok = False
                break
            l1_abs, l2_abs = -l1, -l2
            if abs(l1_abs - _ITV3_TE_SHORT) < _ITV3_TE_DELTA and abs(l2_abs - _ITV3_TE_LONG) < _ITV3_TE_DELTA * 2:
                bit = 0
            elif abs(l1_abs - _ITV3_TE_LONG) < _ITV3_TE_DELTA * 2 and abs(l2_abs - _ITV3_TE_SHORT) < _ITV3_TE_DELTA:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 4

        if ok and count == _ITV3_BITS:
            return {"protocol": "Intertechno_V3", "key": value, "bit_len": _ITV3_BITS, "te": _ITV3_TE_SHORT}
    return None


def encode_intertechno_v3(key: int, bits: int = _ITV3_BITS, te: int = 275) -> str | None:
    if bits != _ITV3_BITS:
        return None
    te = te or _ITV3_TE_SHORT
    te_long = te * 5
    parts: list[int] = [te, -(te * 38), te, -(te * 10)]
    for i in range(bits - 1, -1, -1):
        bit = (key >> i) & 1
        if bit:
            parts += [te, -te_long, te, -te]
        else:
            parts += [te, -te, te, -te_long]
    return " ".join(str(p) for p in parts)
