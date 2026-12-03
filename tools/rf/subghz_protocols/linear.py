"""Linear: 10-bit fixed code. Opposite pulse order from the CAME family —
each bit is (HIGH, LOW), "0" = (short, long), "1" = (long, short) — and
the very last bit's LOW slot is a long end-of-frame gap (not a normal
short/long duration) whose length also happens to double as the sync gap
the next frame's decode scans for.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_LINEAR_TE_SHORT, _LINEAR_TE_LONG, _LINEAR_TE_DELTA = 500, 1500, 350
_LINEAR_BITS = 10
_LINEAR_GAP_CENTER = _LINEAR_TE_SHORT * 42
_LINEAR_GAP_TOL = _LINEAR_TE_DELTA * 15


def decode_linear(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - _LINEAR_GAP_CENTER) >= _LINEAR_GAP_TOL:
            continue
        idx = start + 1
        value = 0
        ok = True
        for i in range(_LINEAR_BITS):
            if idx + 1 >= n:
                ok = False
                break
            hi, lo = parts[idx], parts[idx + 1]
            if hi <= 0 or lo >= 0:
                ok = False
                break
            lo_abs = -lo
            is_last = i == _LINEAR_BITS - 1
            lo_ok_long = abs(lo_abs - _LINEAR_GAP_CENTER) < _LINEAR_GAP_TOL if is_last else \
                abs(lo_abs - _LINEAR_TE_LONG) < _LINEAR_TE_DELTA
            lo_ok_short = abs(lo_abs - _LINEAR_GAP_CENTER) < _LINEAR_GAP_TOL if is_last else \
                abs(lo_abs - _LINEAR_TE_SHORT) < _LINEAR_TE_DELTA
            if abs(hi - _LINEAR_TE_SHORT) < _LINEAR_TE_DELTA and lo_ok_long:
                bit = 0
            elif abs(hi - _LINEAR_TE_LONG) < _LINEAR_TE_DELTA and lo_ok_short:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            idx += 2
        if ok:
            return {"protocol": "Linear", "key": value, "bit_len": _LINEAR_BITS, "te": _LINEAR_TE_SHORT}
    return None


def encode_linear(key: int, bits: int = _LINEAR_BITS, te: int = 500) -> str | None:
    if bits != _LINEAR_BITS:
        return None
    te = te or _LINEAR_TE_SHORT
    te_long = te * 3
    parts: list[int] = []
    for i in range(bits - 1, 0, -1):
        bit = (key >> i) & 1
        parts += [te_long, -te] if bit else [te, -te_long]
    if key & 1:
        parts += [te_long, -(te * 42)]
    else:
        parts += [te, -(te * 44)]
    return " ".join(str(p) for p in parts)
