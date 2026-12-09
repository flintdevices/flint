"""Ford V0 — Manchester-coded rolling code (issue #247, ProtoPirate port).

Ported from ProtoPirate's protocols/ford_v0.c. That file's *encoder* builds
its Manchester bitstream with explicit, literal mark/space rules (no
library call) -- this port's decode_ford_v0() is derived as the exact
algebraic inverse of that encoder, rather than from Flipper's generic
lib/toolbox/manchester_decoder.c state machine (unavailable here and
unnecessary: the encoder alone fully determines the bit mapping).

Transmitted bitstream per burst (79 Manchester bits total, firmware sends
6 repeated bursts -- this port emits one, like chrysler_v0.py):
  bit 0        "first_bit" = bit62 of tx_key1 (tx_key1 = ~key1, 64-bit);
               own encoding rule, not the generic table below.
  bits 1..62   bits 61..0 of tx_key1, Manchester-coded against the
               previous *bit value* (not level) via the generic
               (prev_bit, curr_bit) table.
  bits 63..78  bits 15..0 of tx_key2 (tx_key2 = ~key2 & 0xFFFF), same table,
               continuing from the last key1 bit.

A synthetic 64th bit (always 1) is prepended by the real decoder before any
Manchester bit is read (subghz_protocol_decoder_ford_v0_feed's Gap->Data
transition hardcodes data_low=1). Combined with key1 = ~combined, this
forces key1's top bit (the header byte's MSB) to always decode as 0 --
a firmware quirk kept here, not a porting bug: that header byte isn't used
by decode_ford_v0 either way.

Generic (prev_bit, curr_bit) -> edges table (prev/curr are bit *values*;
the level right after a bit's edges always equals that bit's value):
  (0,0): mark(short)  space(short)
  (0,1): mark(long)
  (1,0):               space(long)
  (1,1):               space(short) mark(short)
Decoding inverts this losslessly: the next edge's level is always NOT the
previous bit value; a long edge gives curr = that edge's level; a short
edge is always followed by a second short edge at the previous level,
giving curr == prev.

decode_ford_v0()/encode_ford_v0() (the byte-shuffle that hides
serial/button/count inside key1/key2) and the CRC matrix are ported
unchanged -- the real firmware does NOT gate decoding on CRC (it's
display-only, see get_string's "CRC:%s"), so decode_chrysler_v0 is reported
with crc_ok regardless of its value.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 250
_TE_LONG = 500
_TE_DELTA = 100
_GAP_US = 3500
_GAP_DELTA = 250
_PREAMBLE_PAIRS = 4
_KEY1_BITS = 64
_KEY2_BITS = 16

_CRC_MATRIX = (
    0xDA, 0xB5, 0x55, 0x6A, 0xAA, 0xAA, 0xAA, 0xD5, 0xB6, 0x6C, 0xCC, 0xD9, 0x99, 0x99, 0x99, 0xB3,
    0x71, 0xE3, 0xC3, 0xC7, 0x87, 0x87, 0x87, 0x8F, 0x0F, 0xE0, 0x3F, 0xC0, 0x7F, 0x80, 0x7F, 0x80,
    0x00, 0x1F, 0xFF, 0xC0, 0x00, 0x7F, 0xFF, 0x80, 0x00, 0x00, 0x00, 0x3F, 0xFF, 0xFF, 0xFF, 0x80,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x7F, 0x23, 0x12, 0x94, 0x84, 0x35, 0xF4, 0x55, 0x84,
)


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _parity8(value: int) -> int:
    return bin(value & 0xFF).count("1") & 1


def _calculate_crc(buf: bytes) -> int:
    """buf is 9 bytes: buf[0..6] = key1 bytes[0..6], buf[7] = checksum/
    key2-high-byte -- `_CRC_MATRIX[row*8+col]` is ANDed against buf[col+1]
    in the original (buf index 1..8); here buf is already that 8-byte
    window (key1 bytes[0:8] with buf[7] replaced by checksum), so col+1
    lines up with buf[col]."""
    crc = 0
    for row in range(8):
        xor_sum = 0
        for col in range(8):
            xor_sum ^= _CRC_MATRIX[row * 8 + col] & buf[col]
        if _parity8(xor_sum):
            crc |= 1 << row
    return crc


def _verify_crc(key1: int, key2: int) -> bool:
    buf = bytearray(8)
    for i in range(8):
        buf[i] = (key1 >> (56 - i * 8)) & 0xFF
    buf[7] = (key2 >> 8) & 0xFF  # checksum, overwrites key1's own byte7
    calculated = _calculate_crc(bytes(buf))
    received = (key2 & 0xFF) ^ 0x80
    return (calculated & 0x7F) == (received & 0x7F)


def _calculate_crc_for_tx(key1: int, checksum: int) -> int:
    buf = bytearray(8)
    for i in range(8):
        buf[i] = (key1 >> (56 - i * 8)) & 0xFF
    buf[7] = checksum
    return _calculate_crc(bytes(buf)) ^ 0x80


def _calculate_checksum(serial: int, count: int, button: int) -> int:
    return (((count >> 24) & 0xFF) + ((count >> 16) & 0xFF) + ((count >> 8) & 0xFF) +
            (count & 0xFF) + ((serial >> 24) & 0xFF) + ((serial >> 16) & 0xFF) +
            ((serial >> 8) & 0xFF) + (serial & 0xFF) + (button << 3)) & 0xFF


def _decode_fields(key1: int, key2: int) -> tuple[int, int, int]:
    buf = [0] * 13
    for i in range(8):
        buf[i] = (key1 >> (56 - i * 8)) & 0xFF
    buf[8] = (key2 >> 8) & 0xFF
    buf[9] = key2 & 0xFF

    tmp = buf[8]
    parity = 0
    parity_any = 1 if tmp != 0 else 0
    while tmp:
        parity ^= tmp & 1
        tmp >>= 1
    buf[11] = parity if parity_any else 0

    if buf[11]:
        xor_byte, limit = buf[7], 7
    else:
        xor_byte, limit = buf[6], 6

    for idx in range(1, limit):
        buf[idx] ^= xor_byte

    if buf[11] == 0:
        buf[7] ^= xor_byte

    orig_b7 = buf[7]
    buf[7] = (orig_b7 & 0xAA) | (buf[6] & 0x55)
    mixed = (buf[6] & 0xAA) | (orig_b7 & 0x55)
    buf[6] = mixed

    serial = (buf[1] << 24) | (buf[2] << 16) | (buf[3] << 8) | buf[4]
    button = (buf[5] >> 3) & 0x0F
    count = ((buf[5] & 0x07) << 16) | (buf[6] << 8) | buf[7]
    return serial, button, count


def _encode_fields(header_byte: int, serial: int, button: int, count: int, checksum: int) -> int:
    buf = [0] * 8
    buf[0] = header_byte & 0xFF
    buf[1] = (serial >> 24) & 0xFF
    buf[2] = (serial >> 16) & 0xFF
    buf[3] = (serial >> 8) & 0xFF
    buf[4] = serial & 0xFF
    buf[5] = ((button & 0x0F) << 3) | ((count >> 16) & 0x0F)

    count_mid = (count >> 8) & 0xFF
    count_low = count & 0xFF
    post_xor_6 = (count_mid & 0xAA) | (count_low & 0x55)
    post_xor_7 = (count_low & 0xAA) | (count_mid & 0x55)

    parity = 0
    tmp = checksum
    while tmp:
        parity ^= tmp & 1
        tmp >>= 1
    parity_bit = (checksum != 0) and (parity != 0)

    if parity_bit:
        xor_byte = post_xor_7
        for idx in (1, 2, 3, 4, 5):
            buf[idx] ^= xor_byte
        buf[6] = post_xor_6 ^ xor_byte
        buf[7] = post_xor_7
    else:
        xor_byte = post_xor_6
        for idx in (1, 2, 3, 4, 5):
            buf[idx] ^= xor_byte
        buf[6] = post_xor_6
        buf[7] = post_xor_7 ^ xor_byte

    key1 = 0
    for b in buf:
        key1 = (key1 << 8) | b
    return key1


def decode_ford_v0(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    edges: list[tuple[bool, int]] = []
    for value in parts:
        edges.append((value > 0, abs(value)))
    n = len(edges)

    for start in range(n):
        i = start
        level, duration = edges[i]
        if not (level and _is_short(duration)):
            continue
        i += 1

        header_count = 0
        ok = True
        while True:
            if i >= n:
                ok = False
                break
            level, duration = edges[i]
            if level or not _is_long(duration):
                ok = False
                break
            i += 1
            if i >= n:
                ok = False
                break
            level, duration = edges[i]
            if not level:
                ok = False
                break
            if _is_long(duration):
                header_count += 1
                i += 1
                continue
            if _is_short(duration):
                i += 1
                break
            ok = False
            break
        if not ok or header_count < _PREAMBLE_PAIRS:
            continue

        if i >= n:
            continue
        level, duration = edges[i]
        if level or abs(duration - _GAP_US) >= _GAP_DELTA:
            continue
        i += 1

        # 1 special first bit + 62 generic key1 bits + 16 generic key2 bits
        bits, i = _decode_bits(edges, i, (_KEY1_BITS - 2) + _KEY2_BITS)
        if bits is None:
            continue

        key1_bits = bits[:63]
        key2_bits = bits[63:]
        tx_key1_partial = 0
        for b in key1_bits:
            tx_key1_partial = (tx_key1_partial << 1) | b
        combined = (1 << 63) | tx_key1_partial
        key1 = (~combined) & 0xFFFFFFFFFFFFFFFF

        tx_key2 = 0
        for b in key2_bits:
            tx_key2 = (tx_key2 << 1) | b
        key2 = (~tx_key2) & 0xFFFF

        serial, button, count = _decode_fields(key1, key2)
        return {
            "protocol": "Ford V0",
            "manufacturer": "Ford",
            "key": key1,
            "bit_len": _KEY1_BITS,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": count,
            "button": button,
            "encrypted": False,
            "crc_ok": _verify_crc(key1, key2),
        }

    return None


def _decode_bits(edges: list[tuple[bool, int]], i: int, remaining: int) -> tuple[list[int] | None, int]:
    """Decode the special first bit, then `remaining` generic bits. Returns
    (bits, next_index) with len(bits) == remaining + 1, or (None, i)."""
    n = len(edges)
    if i >= n:
        return None, i
    level, duration = edges[i]
    if not level:
        return None, i
    if _is_long(duration):
        first_bit = 1
        i += 1
    elif _is_short(duration):
        i += 1
        if i >= n:
            return None, i
        level2, duration2 = edges[i]
        if level2 or not _is_long(duration2):
            return None, i
        first_bit = 0
        i += 1
    else:
        return None, i

    bits = [first_bit]
    prev = first_bit
    for _ in range(remaining):
        if i >= n:
            return None, i
        level, duration = edges[i]
        if level == bool(prev):
            return None, i
        if _is_long(duration):
            curr = 1 if level else 0
            i += 1
        elif _is_short(duration):
            i += 1
            if i >= n:
                return None, i
            level2, duration2 = edges[i]
            if level2 != bool(prev) or not _is_short(duration2):
                return None, i
            curr = prev
            i += 1
        else:
            return None, i
        bits.append(curr)
        prev = curr

    return bits, i


def encode_with_key_ford_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Ford V0 burst carrying `key` as the 32-bit serial, under
    `counter` (masked to 19 bits -- the real firmware's own encode/decode
    pair only round-trips count's low 19 bits, see module docstring in the
    counter-mask line below). Always encodes button=2 (Lock) -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _KEY1_BITS):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFFFF
    count = counter & 0x7FFFF  # see _decode_fields: only 19 bits survive
    button = 2

    checksum = _calculate_checksum(serial, count, button)
    key1 = _encode_fields(0, serial, button, count, checksum)
    crc = _calculate_crc_for_tx(key1, checksum)
    key2 = ((checksum << 8) | crc) & 0xFFFF

    tx_key1 = (~key1) & 0xFFFFFFFFFFFFFFFF
    tx_key2 = (~key2) & 0xFFFF

    transmitted_bits = [(tx_key1 >> shift) & 1 for shift in range(62, -1, -1)]
    transmitted_bits += [(tx_key2 >> shift) & 1 for shift in range(15, -1, -1)]

    parts: list[int] = [_TE_SHORT, -_TE_LONG]
    for _ in range(_PREAMBLE_PAIRS):
        parts += [_TE_LONG, -_TE_LONG]
    parts += [_TE_SHORT, -_GAP_US]

    first_bit = transmitted_bits[0]
    if first_bit:
        parts += [_TE_LONG]
    else:
        parts += [_TE_SHORT, -_TE_LONG]

    prev = first_bit
    for curr in transmitted_bits[1:]:
        if prev == 0 and curr == 0:
            parts += [_TE_SHORT, -_TE_SHORT]
        elif prev == 0 and curr == 1:
            parts += [_TE_LONG]
        elif prev == 1 and curr == 0:
            parts += [-_TE_LONG]
        else:
            parts += [-_TE_SHORT, _TE_SHORT]
        prev = curr

    return " ".join(str(p) for p in parts)
