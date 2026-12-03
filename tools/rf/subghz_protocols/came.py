"""CAME: 12 or 24-bit fixed code. See _common.py for the shared "CAME
family" frame shape (header, start bit, (LOW, HIGH) bit pairs)."""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _decode_came_family, _encode_came_family, _parse

_CAME_TE_SHORT, _CAME_TE_LONG, _CAME_TE_DELTA = 320, 640, 150
_CAME_BIT_COUNTS = frozenset({12, 24})


def decode_came(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_CAME_TE_SHORT * 56, header_tol=_CAME_TE_DELTA * 63,
        start_center=_CAME_TE_SHORT, start_tol=_CAME_TE_DELTA,
        te_short=_CAME_TE_SHORT, te_long=_CAME_TE_LONG,
        short_tol=_CAME_TE_DELTA, long_tol=_CAME_TE_DELTA,
        gap_threshold=_CAME_TE_SHORT * 4, valid_bit_counts=_CAME_BIT_COUNTS, max_bits=24,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "CAME", "key": key, "bit_len": bits, "te": _CAME_TE_SHORT}


def encode_came(key: int, bits: int = 24, te: int = 320) -> str | None:
    if bits not in _CAME_BIT_COUNTS:
        return None
    header_mult = 76 if bits == 24 else 47
    return _encode_came_family(key, bits, te or _CAME_TE_SHORT, header_mult=header_mult, start_is_long=False)
