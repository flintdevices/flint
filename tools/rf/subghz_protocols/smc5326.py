"""SMC5326 (AX5326 chip, common DIP-switch gate/garage remotes): 25-bit
fixed code. Each bit is (HIGH, LOW), "0" = (short, long), "1" = (long,
short) — same convention as the CAME family, just HIGH-first instead of
LOW-first. A leading sync (LOW, 24x short) precedes the data, and a fixed
stop-bit + guard pair (HIGH short, LOW 25x short) follows it, purely to
mark end-of-frame — it carries no bit value of its own.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_SMC5326_TE_SHORT, _SMC5326_TE_LONG, _SMC5326_TE_DELTA = 300, 900, 200
_SMC5326_BITS = 25
_SMC5326_SYNC_CENTER = _SMC5326_TE_SHORT * 24
_SMC5326_SYNC_TOL = _SMC5326_TE_DELTA * 12
_SMC5326_END_THRESHOLD = _SMC5326_TE_LONG * 2


def decode_smc5326(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        lo = parts[start]
        if lo >= 0 or abs(-lo - _SMC5326_SYNC_CENTER) >= _SMC5326_SYNC_TOL:
            continue
        idx = start + 1
        value = 0
        count = 0
        ok = True
        while count < _SMC5326_BITS:
            if idx + 1 >= n:
                ok = False
                break
            hi, lo2 = parts[idx], parts[idx + 1]
            if hi <= 0 or lo2 >= 0:
                ok = False
                break
            lo2_abs = -lo2
            if lo2_abs >= _SMC5326_END_THRESHOLD:
                ok = False
                break
            if abs(hi - _SMC5326_TE_SHORT) < _SMC5326_TE_DELTA and abs(lo2_abs - _SMC5326_TE_LONG) < _SMC5326_TE_DELTA * 3:
                bit = 0
            elif abs(hi - _SMC5326_TE_LONG) < _SMC5326_TE_DELTA * 3 and abs(lo2_abs - _SMC5326_TE_SHORT) < _SMC5326_TE_DELTA:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            count += 1
            idx += 2
        if not ok:
            continue
        if idx + 1 >= n:
            continue
        hi, lo2 = parts[idx], parts[idx + 1]
        if hi <= 0 or lo2 >= 0:
            continue
        if -lo2 < _SMC5326_END_THRESHOLD:
            continue
        return {"protocol": "SMC5326", "key": value, "bit_len": _SMC5326_BITS, "te": _SMC5326_TE_SHORT}
    return None


def encode_smc5326(key: int, bits: int = _SMC5326_BITS, te: int = 300) -> str | None:
    if bits != _SMC5326_BITS:
        return None
    te = te or _SMC5326_TE_SHORT
    te_long = te * 3
    parts: list[int] = [-(te * 24)]
    for i in range(bits - 1, -1, -1):
        bit = (key >> i) & 1
        parts += [te_long, -te] if bit else [te, -te_long]
    parts += [te, -(te * 25)]
    return " ".join(str(p) for p in parts)
