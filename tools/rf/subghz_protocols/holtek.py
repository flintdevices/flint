"""Holtek: 40-bit fixed code, top nibble must read 0x5. See _common.py for
the shared "CAME family" frame shape (header, start bit, (LOW, HIGH) bit
pairs)."""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _decode_came_family, _encode_came_family, _parse

_HOLTEK_TE_SHORT, _HOLTEK_TE_LONG, _HOLTEK_TE_DELTA = 430, 860, 100
_HOLTEK_BITS = 40
_HOLTEK_HEADER_NIBBLE = 0x5


def _holtek_header_ok(value: int, count: int) -> bool:
    return count == _HOLTEK_BITS and (value >> (count - 4)) & 0xF == _HOLTEK_HEADER_NIBBLE


def decode_holtek(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_HOLTEK_TE_SHORT * 36, header_tol=_HOLTEK_TE_DELTA * 36,
        start_center=_HOLTEK_TE_SHORT, start_tol=_HOLTEK_TE_DELTA,
        te_short=_HOLTEK_TE_SHORT, te_long=_HOLTEK_TE_LONG,
        short_tol=_HOLTEK_TE_DELTA, long_tol=_HOLTEK_TE_DELTA * 2,
        gap_threshold=_HOLTEK_TE_SHORT * 10 + _HOLTEK_TE_DELTA,
        valid_bit_counts=(_HOLTEK_BITS,), max_bits=_HOLTEK_BITS,
        header_validator=_holtek_header_ok,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "Holtek", "key": key, "bit_len": bits, "te": _HOLTEK_TE_SHORT}


def encode_holtek(key: int, bits: int = _HOLTEK_BITS, te: int = 430) -> str | None:
    if bits != _HOLTEK_BITS:
        return None
    return _encode_came_family(key, bits, te or _HOLTEK_TE_SHORT, header_mult=36, start_is_long=False)
