"""Nice FLO: 12..24-bit fixed code. See _common.py for the shared "CAME
family" frame shape (header, start bit, (LOW, HIGH) bit pairs)."""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _decode_came_family, _encode_came_family, _parse

_NICE_FLO_TE_SHORT, _NICE_FLO_TE_LONG, _NICE_FLO_TE_DELTA = 700, 1400, 200
_NICE_FLO_BIT_COUNTS = range(12, 25)


def decode_nice_flo(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_NICE_FLO_TE_SHORT * 36, header_tol=_NICE_FLO_TE_DELTA * 36,
        start_center=_NICE_FLO_TE_SHORT, start_tol=_NICE_FLO_TE_DELTA,
        te_short=_NICE_FLO_TE_SHORT, te_long=_NICE_FLO_TE_LONG,
        short_tol=_NICE_FLO_TE_DELTA, long_tol=_NICE_FLO_TE_DELTA,
        gap_threshold=_NICE_FLO_TE_SHORT * 4, valid_bit_counts=_NICE_FLO_BIT_COUNTS, max_bits=24,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "Nice FLO", "key": key, "bit_len": bits, "te": _NICE_FLO_TE_SHORT}


def encode_nice_flo(key: int, bits: int = 12, te: int = 700) -> str | None:
    if bits not in _NICE_FLO_BIT_COUNTS:
        return None
    return _encode_came_family(key, bits, te or _NICE_FLO_TE_SHORT, header_mult=36, start_is_long=False)
