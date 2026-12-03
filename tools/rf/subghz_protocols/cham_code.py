"""Cham_Code (Chamberlain garage-door DIP code): the odd one out. A 7, 8 or
9-bit DIP switch setting is packed into a fixed-size "tetrad" frame (each
DIP bit becomes a 4-chip symbol: STOP=0b0001, BIT_1=0b0011, BIT_0=0b0111,
i.e. (LOW, HIGH) = (3,1)/(2,2)/(1,3) chips of te_short each), with the
DIP tetrads interleaved among fixed framing tetrads per bit-width. Ported
bit-for-bit from chamberlain_code.c's check_mask_and_parse/bit_to_code —
the arithmetic is idiosyncratic by design, not derivable from first
principles, so this is a literal translation rather than a re-derivation.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_CHAM_TE_SHORT, _CHAM_TE_DELTA = 1000, 200
_CHAM_MIN_BITS = 10  # Flipper's min_count_bit_for_found (tetrad count, not DIP bits)
_CHAM_MAX_TETRADS = 11
_CHAM_HEADER_CENTER = _CHAM_TE_SHORT * 39
_CHAM_HEADER_TOL = _CHAM_TE_DELTA * 20

_CHAM_STOP, _CHAM_BIT1, _CHAM_BIT0 = 0b0001, 0b0011, 0b0111
_CHAM_TETRAD_CHIPS = {_CHAM_STOP: (3, 1), _CHAM_BIT1: (2, 2), _CHAM_BIT0: (1, 3)}

_CHAM_MASK7, _CHAM_CHECK7 = 0xF000000FF0F, 0x10000001101
_CHAM_MASK8, _CHAM_CHECK8 = 0xF00000F00F, 0x1000001001
_CHAM_MASK9, _CHAM_CHECK9 = 0xF000000000F, 0x10000000001
_CHAM_FULL_MASK = (1 << 48) - 1


def _cham_bit_to_code(key: int, size: int) -> int:
    data = 0
    for i in range(size):
        bit = (key >> (size - i - 1)) & 1
        data = (data << 4) | (_CHAM_BIT1 if bit else _CHAM_BIT0)
    return data


def _cham_code_to_bit(data: int, size: int) -> int | None:
    value = 0
    for i in range(size):
        nibble = data & 0xF
        if nibble == _CHAM_BIT0:
            bit = 0
        elif nibble == _CHAM_BIT1:
            bit = 1
        else:
            return None
        value |= bit << i
        data >>= 4
    return value


def _cham_check_mask_and_parse(decode_data: int, count: int) -> tuple[int, int] | None:
    if count > _CHAM_MIN_BITS + 1:
        return None
    if (decode_data & _CHAM_MASK7) == _CHAM_CHECK7:
        cleared = decode_data & (~_CHAM_MASK7 & _CHAM_FULL_MASK)
        value, bits = (cleared >> 12) | ((cleared >> 4) & 0xF), 7
    elif (decode_data & _CHAM_MASK8) == _CHAM_CHECK8:
        cleared = decode_data & (~_CHAM_MASK8 & _CHAM_FULL_MASK)
        value, bits = (cleared >> 4) | (_CHAM_BIT0 << 8), 8
    elif (decode_data & _CHAM_MASK9) == _CHAM_CHECK9:
        cleared = decode_data & (~_CHAM_MASK9 & _CHAM_FULL_MASK)
        value, bits = cleared >> 4, 9
    else:
        return None
    key = _cham_code_to_bit(value, bits)
    if key is None:
        return None
    return key, bits


def decode_cham_code(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - _CHAM_HEADER_CENTER) >= _CHAM_HEADER_TOL:
            continue
        idx = start + 1
        if idx >= n or parts[idx] <= 0 or abs(parts[idx] - _CHAM_TE_SHORT) >= _CHAM_TE_DELTA:
            continue
        idx += 1

        decode_data, count, ok = _CHAM_STOP, 1, True
        while count < _CHAM_MAX_TETRADS:
            if idx >= n or parts[idx] >= 0:
                break
            low_abs = -parts[idx]
            if low_abs > _CHAM_TE_SHORT * 5:
                break
            idx += 1
            if idx >= n or parts[idx] <= 0:
                ok = False
                break
            high = parts[idx]
            idx += 1
            if abs(low_abs - _CHAM_TE_SHORT * 3) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT) < _CHAM_TE_DELTA:
                tetrad = _CHAM_STOP
            elif abs(low_abs - _CHAM_TE_SHORT * 2) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT * 2) < _CHAM_TE_DELTA:
                tetrad = _CHAM_BIT1
            elif abs(low_abs - _CHAM_TE_SHORT) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT * 3) < _CHAM_TE_DELTA:
                tetrad = _CHAM_BIT0
            else:
                ok = False
                break
            decode_data = (decode_data << 4) | tetrad
            count += 1

        if not ok or count < _CHAM_MIN_BITS:
            continue
        parsed = _cham_check_mask_and_parse(decode_data, count)
        if parsed is None:
            continue
        key, bits = parsed
        return {"protocol": "Cham_Code", "key": key, "bit_len": bits, "te": _CHAM_TE_SHORT}
    return None


def encode_cham_code(key: int, bits: int, te: int = 1000) -> str | None:
    te = te or _CHAM_TE_SHORT
    data = _cham_bit_to_code(key, bits)
    if bits == 7:
        composite, n_tetrads = ((data >> 4) << 16) | ((data & 0xF) << 4) | _CHAM_CHECK7, 11
    elif bits == 8:
        composite, n_tetrads = ((data >> 12) << 16) | ((data & 0xFF) << 4) | _CHAM_CHECK8, 10
    elif bits == 9:
        composite, n_tetrads = (data << 4) | _CHAM_CHECK9, 11
    else:
        return None

    chips: list[tuple[int, int]] = []
    for i in range(n_tetrads - 1, -1, -1):
        tetrad = (composite >> (i * 4)) & 0xF
        pair = _CHAM_TETRAD_CHIPS.get(tetrad)
        if pair is None:
            return None
        chips.append(pair)

    guard_low, first_high = chips[0]
    parts: list[int] = [-(te * (36 + guard_low)), te * first_high]
    for low_units, high_units in chips[1:]:
        parts += [-(te * low_units), te * high_units]
    return " ".join(str(p) for p in parts)
