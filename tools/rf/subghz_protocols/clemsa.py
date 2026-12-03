"""Clemsa (also sold as Berner / Elka / Tedsen / Teletaster): 18-bit fixed
code. Each bit is (HIGH, LOW), "0" = (short, long), "1" = (long, short) —
same convention as Dooya/Linear. No separate start bit: the leading sync
(a LOW of 51x short) doubles as the trailing gap after the 18th bit (the
real encoder's last bit extends its LOW by 7x long so a repeated
transmission's trailing gap also serves as the next repeat's leading
sync) — encode_clemsa includes that leading sync explicitly so a single
encoded frame is self-decodable without needing a second repeat.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_CLEMSA_TE_SHORT, _CLEMSA_TE_LONG, _CLEMSA_TE_DELTA = 385, 2695, 150
_CLEMSA_BITS = 18
_CLEMSA_SYNC_CENTER = _CLEMSA_TE_SHORT * 51
_CLEMSA_SYNC_TOL = _CLEMSA_TE_DELTA * 25


def decode_clemsa(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        lo = parts[start]
        if lo >= 0 or abs(-lo - _CLEMSA_SYNC_CENTER) >= _CLEMSA_SYNC_TOL:
            continue
        idx = start + 1
        value = 0
        count = 0
        ok = True
        while True:
            if idx + 1 >= n:
                ok = False
                break
            hi, lo2 = parts[idx], parts[idx + 1]
            if hi <= 0 or lo2 >= 0:
                ok = False
                break
            lo2_abs = -lo2
            if abs(hi - _CLEMSA_TE_SHORT) < _CLEMSA_TE_DELTA and abs(lo2_abs - _CLEMSA_TE_LONG) < _CLEMSA_TE_DELTA * 3:
                bit = 0
            elif abs(hi - _CLEMSA_TE_LONG) < _CLEMSA_TE_DELTA * 3 and abs(lo2_abs - _CLEMSA_TE_SHORT) < _CLEMSA_TE_DELTA:
                bit = 1
            elif abs(lo2_abs - _CLEMSA_SYNC_CENTER) < _CLEMSA_SYNC_TOL:
                if abs(hi - _CLEMSA_TE_SHORT) < _CLEMSA_TE_DELTA:
                    bit = 0
                elif abs(hi - _CLEMSA_TE_LONG) < _CLEMSA_TE_DELTA * 3:
                    bit = 1
                else:
                    ok = False
                    break
                value = (value << 1) | bit
                count += 1
                break
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 2
        if ok and count == _CLEMSA_BITS:
            return {"protocol": "Clemsa", "key": value, "bit_len": _CLEMSA_BITS, "te": _CLEMSA_TE_SHORT}
    return None


def encode_clemsa(key: int, bits: int = _CLEMSA_BITS, te: int = 385) -> str | None:
    if bits != _CLEMSA_BITS:
        return None
    te = te or _CLEMSA_TE_SHORT
    te_long = te * 7
    parts: list[int] = [-(te * 51)]
    for i in range(bits - 1, 0, -1):
        bit = (key >> i) & 1
        parts += [te_long, -te] if bit else [te, -te_long]
    bit0 = key & 1
    if bit0:
        parts += [te_long, -(te + te_long * 7)]
    else:
        parts += [te, -(te_long + te_long * 7)]
    return " ".join(str(p) for p in parts)
