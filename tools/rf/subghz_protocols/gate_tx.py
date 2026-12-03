"""GateTX: 24-bit fixed code, HIGH start bit is the long unit. See
_common.py for the shared "CAME family" frame shape (header, start bit,
(LOW, HIGH) bit pairs)."""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _decode_came_family, _encode_came_family, _parse

_GATE_TX_TE_SHORT, _GATE_TX_TE_LONG, _GATE_TX_TE_DELTA = 350, 700, 100
_GATE_TX_BITS = 24


def decode_gate_tx(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_GATE_TX_TE_SHORT * 47, header_tol=_GATE_TX_TE_DELTA * 47,
        start_center=_GATE_TX_TE_LONG, start_tol=_GATE_TX_TE_DELTA * 3,
        te_short=_GATE_TX_TE_SHORT, te_long=_GATE_TX_TE_LONG,
        short_tol=_GATE_TX_TE_DELTA, long_tol=_GATE_TX_TE_DELTA * 3,
        gap_threshold=_GATE_TX_TE_SHORT * 10 + _GATE_TX_TE_DELTA,
        valid_bit_counts=(_GATE_TX_BITS,), max_bits=_GATE_TX_BITS,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "GateTX", "key": key, "bit_len": bits, "te": _GATE_TX_TE_SHORT}


def encode_gate_tx(key: int, bits: int = _GATE_TX_BITS, te: int = 350) -> str | None:
    if bits != _GATE_TX_BITS:
        return None
    return _encode_came_family(key, bits, te or _GATE_TX_TE_SHORT, header_mult=49, start_is_long=True)
