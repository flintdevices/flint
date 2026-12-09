"""Chrysler V0 — dual-payload rolling code (issue #246, ProtoPirate port).

Ported from ProtoPirate's protocols/chrysler_v0.c. The real transmission
sends two 80-bit payloads back to back ("Plain_A" and "Plain_B", linked by
counter_b = counter_a - 1): either one is sufficient to recover the serial
and button, so this port only encodes/decodes a single 80-bit payload per
frame — a transmission-redundancy detail is dropped, the bit-level
algorithm (transform_block, the seed/button detection, the XOR table) is
kept exact.

Payload shape (80 bits = 10 bytes), MSB-first on air:
  byte0        = (reverse6(seed) << 2) | header_low2   (seed == counter, 0-63)
  bytes1..8    = transform_block(plain, seed, button)  -- plain XORed with
                 a seed-derived mask, same transform both ways (self-inverse)

`plain` (9 bytes, pre-transform) is never transmitted in the clear, but the
mask is byte-uniform, so every byte-equality/XOR check the firmware uses to
verify a packet ("check_ok") and detect the button is also mask-invariant.
Encoding chooses `plain` bytes that satisfy those checks by construction
rather than reverse-engineering their full semantics (see
_build_even_plain/_build_odd_plain below).

Timing: every bit is (mark, long space) at a ~3.5-4ms period -- slow, no
single Te like most protocols here, so `te` is accepted (interface
compatibility, _RollingProtocol.encode_with_key) but unused: the four
timing constants below are fixed by the hardware, not scaled.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 0x12C       # 300  -- "0" bit mark, and every preamble mark
_TE_DELTA = 0x96        # 150
_TE_LONG_A = 0xD48      # 3400 -- space after a "1" bit
_TE_LONG_B = 0xE74      # 3700 -- space after a "0" bit, and every preamble space
_TE_LONG_DELTA = 0x190  # 400
_TE_GAP = 0x1F40        # 8000  -- threshold: a space this long ends a run
_TE_ONE_SHORT = 0x258   # 600  -- "1" bit mark
_FRAME_GAP = 0x3CF0     # 15600 -- the actual gap used after preamble/payload
_PREAMBLE_PAIRS = 24
_MIN_PREAMBLE_PAIRS = 16  # firmware requires packet_bit_count > 15
_BIT_LEN = 0x50  # 80

_XOR_TABLE = (
    0x0F, 0x02, 0x40, 0x0C, 0x30, 0x0E, 0x70, 0x08,
    0x10, 0x0A, 0x50, 0xF4, 0x2F, 0xF6, 0x6F, 0xF0,
)


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) <= _TE_DELTA


def _is_long_space(duration: int) -> bool:
    return (abs(duration - _TE_LONG_A) <= _TE_LONG_DELTA or
            abs(duration - _TE_LONG_B) <= _TE_LONG_DELTA)


def _reverse6(value: int) -> int:
    out = 0
    for _ in range(6):
        out = (out << 1) | (value & 1)
        value >>= 1
    return out & 0x3F


def _transform_block(data: bytes, seed: int, button: int) -> bytes:
    mask = _XOR_TABLE[seed & 0x0F]
    if button == 1:
        mask ^= 0xF0 if (seed & 1) else 0x0F
    return bytes(b ^ mask for b in data)


def _decode_packet(key64: int, data2: int) -> dict | None:
    key = key64.to_bytes(8, "big")
    seed = _reverse6(key[0] >> 2)
    b1_xor_b6 = key[6] ^ key[1]
    msb_set = (key[0] & 0x80) != 0

    if msb_set:
        key2_low = data2 & 0xFF
        check_ok = (key[1] == key[5]) and (b1_xor_b6 == 0x62)
        button = 2 if ((key2_low ^ key[4]) == 0x10) else 1
    else:
        check_ok = False
        button = 1
        if (key[1] ^ 0xC3) == key[5]:
            if b1_xor_b6 == 0x04:
                check_ok = True
            else:
                check_ok = b1_xor_b6 == 0x08
                if b1_xor_b6 == 0x08:
                    button = 2
        else:
            if b1_xor_b6 == 0x08:
                button = 2

    if not check_ok:
        return None

    encoded = bytes([key[1], key[2], key[3], key[4], key[5], key[6], key[7],
                      (data2 >> 8) & 0xFF, data2 & 0xFF])
    decoded = _transform_block(encoded, seed, button)

    if seed & 1:
        serial = (decoded[0] << 24) | (decoded[1] << 16) | (decoded[2] << 8) | decoded[7]
    else:
        serial = (decoded[0] << 24) | (decoded[1] << 16) | (decoded[2] << 8) | decoded[3]

    return {
        "protocol": "Chrysler V0",
        "manufacturer": "Chrysler",
        "key": (key64 << 16) | data2,
        "bit_len": _BIT_LEN,
        "te": _TE_SHORT,
        "serial": serial,
        "counter": seed,
        "button": button,
        "encrypted": False,
    }


def decode_chrysler_v0(data: str) -> dict | None:
    """Decode a flint signal["data"] timing string as a Chrysler V0 frame.
    Scans for >=16 preamble pairs, a sync pair (mark + a space > TE_GAP),
    then exactly 80 data bit-pairs; rejects (returns None for this start
    position and keeps scanning) a packet that fails the firmware's own
    check_ok validation -- a Chrysler V0 frame that doesn't pass check_ok
    is noise, same as in the real decoder.
    """
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)

    for start in range(n - 1):
        i = start
        preamble_pairs = 0
        while i + 1 < n:
            mark, space = parts[i], parts[i + 1]
            if mark <= 0 or space >= 0:
                break
            if not (_is_short(mark) and _is_long_space(-space)):
                break
            preamble_pairs += 1
            i += 2
        if preamble_pairs < _MIN_PREAMBLE_PAIRS:
            continue

        if i + 1 >= n:
            continue
        sync_mark, sync_space = parts[i], parts[i + 1]
        if sync_mark <= 0 or sync_space >= 0:
            continue
        if not _is_short(sync_mark) or (-sync_space) <= _TE_GAP:
            continue
        i += 2

        bits: list[int] = []
        ok = True
        for _ in range(_BIT_LEN):
            if i + 1 >= n:
                ok = False
                break
            mark, space = parts[i], parts[i + 1]
            if mark <= 0 or space >= 0 or not _is_long_space(-space):
                ok = False
                break
            if _is_short(mark):
                bits.append(0)
            elif mark <= 750:
                bits.append(1)
            else:
                ok = False
                break
            i += 2
        if not ok:
            continue

        value = 0
        for bit in bits:
            value = (value << 1) | bit
        result = _decode_packet(value >> 16, value & 0xFFFF)
        if result is not None:
            return result

    return None


def _build_even_plain(serial: bytes) -> bytearray:
    """plain_a shape: decoded[0..3] == serial; satisfies the even-seed
    (msb_set == False) check_ok branch (key[1]^0xC3==key[5] and
    b1_xor_b6==0x04) and keeps the detected button at 1 by construction,
    independent of the seed-derived mask (the mask XORs every byte alike,
    so it cancels out of every equality/XOR check below)."""
    plain = bytearray(9)
    plain[0:4] = serial
    plain[4] = plain[0] ^ 0xC3
    plain[5] = plain[0] ^ 0x04
    return plain


def _build_odd_plain(serial: bytes) -> bytearray:
    """plain_b shape: decoded[0,1,2,7] == serial; satisfies the odd-seed
    (msb_set == True) check_ok branch (key[1]==key[5] and b1_xor_b6==0x62)
    and keeps the detected button at 1 (plain[8] == plain[3] keeps
    data2_lo ^ key[4] off 0x10)."""
    plain = bytearray(9)
    plain[0], plain[1], plain[2], plain[7] = serial[0], serial[1], serial[2], serial[3]
    plain[4] = plain[0]
    plain[5] = plain[0] ^ 0x62
    plain[8] = plain[3]
    return plain


def encode_with_key_chrysler_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Chrysler V0 frame (preamble + sync + 80 data bits + a
    closing gap) carrying `key` as the 32-bit serial, under `counter`
    (0-63, the "seed"). Always encodes with button=1 (Lock) -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: this protocol's timings are
    fixed hardware constants, not one scalable Te.
    """
    if bits not in (0, _BIT_LEN):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFFFF
    serial_bytes = serial.to_bytes(4, "big")
    seed = counter & 0x3F
    button = 1

    plain = _build_odd_plain(serial_bytes) if (seed & 1) else _build_even_plain(serial_bytes)
    transformed = _transform_block(bytes(plain), seed, button)
    payload = bytes([(_reverse6(seed) << 2)]) + transformed  # header_low2 = 0

    parts: list[int] = []
    for _ in range(_PREAMBLE_PAIRS):
        parts += [_TE_SHORT, -_TE_LONG_B]
    parts += [_TE_SHORT, -_FRAME_GAP]

    for bit_index in range(80):
        byte = payload[bit_index >> 3]
        shift = 7 - (bit_index & 7)
        bit = (byte >> shift) & 1
        parts += [_TE_ONE_SHORT if bit else _TE_SHORT,
                  -(_TE_LONG_A if bit else _TE_LONG_B)]

    parts += [_TE_SHORT, -_FRAME_GAP]
    return " ".join(str(p) for p in parts)
