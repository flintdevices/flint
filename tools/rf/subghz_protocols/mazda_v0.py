"""Mazda V0, AM variant — Manchester rolling code (issue #250, ProtoPirate
port).

Ported from ProtoPirate's protocols/mazda_v0.c. Like kia_v1.py, its
encoder (pp_emit_byte_manchester -> pp_emit_manchester_bit -> plain
pp_emit, no merge) never coalesces adjacent same-level half-bit pulses,
so decoding a bit is just reading the level of the first edge of each
SHORT/SHORT pair -- no external manchester_advance table needed.

The real preamble is two segments: 12 bytes of 0xFF, a long gap, then 2
more 0xFF bytes + the sync byte (0xD7). Feeding that gap while still in
the decoder's Preamble step resets it completely (same "outer preamble
is for radio AGC, not framing" pattern as honda_v1/kia_v1's extra
preamble pulses) -- so this port's encoder only emits the second segment,
which is what the decoder's "16 consecutive 1-bits then the literal byte
0xD7" sync scan actually needs.

mazda_v0_decode_key()/_encode_key()'s XOR-descramble (keyed by its own
data[limit] byte, with a parity-dependent column swap for the two
counter-nibble bytes) and the additive checksum (display-only was *not*
the case here -- the real decoder DOES gate its callback on checksum
match, see subghz_protocol_decoder_mazda_v0_feed's second `if`) are
ported unchanged. The whole 64-bit key is bit-inverted on air (`~raw`
per byte out, `~decode_data` back in) -- also ported unchanged.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 250
_GAP_US = 0xCB20
_SYNC_BYTE = 0xD7
_TAIL_BYTE = 0x5A
_PREAMBLE_ONES = 16
_BIT_LEN = 64
_MASK64 = (1 << 64) - 1

_BUTTON_NAMES = {0x01: "Lock", 0x02: "Unlock", 0x04: "Trunk", 0x08: "Remote"}


def _parity8(value: int) -> int:
    return bin(value & 0xFF).count("1") & 1


def _calculate_checksum(serial: int, button: int, counter: int) -> int:
    counter &= 0xFFFFF
    return (((serial >> 24) & 0xFF) + ((serial >> 16) & 0xFF) + ((serial >> 8) & 0xFF) +
            (serial & 0xFF) + ((counter >> 8) & 0xFF) + (counter & 0xFF) +
            ((((counter >> 16) & 0x0F) | ((button & 0x0F) << 4)) & 0xFF)) & 0xFF


def _decode_key(data64: int) -> tuple[int, int, int]:
    data = bytearray(data64.to_bytes(8, "big"))
    parity = _parity8(data[7]) != 0
    limit = 6 if parity else 5
    mask = data[limit]

    for i in range(limit):
        data[i] ^= mask
    if not parity:
        data[6] ^= mask

    counter_lo = (data[5] & 0x55) | (data[6] & 0xAA)
    counter_mid = (data[6] & 0x55) | (data[5] & 0xAA)

    serial = (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]
    button = (data[4] >> 4) & 0x0F
    counter = ((data[4] & 0x0F) << 16) | (counter_mid << 8) | counter_lo
    return serial, button, counter


def _encode_key(serial: int, button: int, counter: int) -> bytes:
    counter &= 0xFFFFF
    button &= 0x0F

    data = [0] * 8
    data[0] = (serial >> 24) & 0xFF
    data[1] = (serial >> 16) & 0xFF
    data[2] = (serial >> 8) & 0xFF
    data[3] = serial & 0xFF
    data[4] = (button << 4) | ((counter >> 16) & 0x0F)
    data[5] = (counter >> 8) & 0xFF
    data[6] = counter & 0xFF
    data[7] = _calculate_checksum(serial, button, counter)

    stored_5 = (data[6] & 0x55) | (data[5] & 0xAA)
    stored_6 = (data[6] & 0xAA) | (data[5] & 0x55)
    xor_mask = stored_5 ^ stored_6
    replace_second = _parity8(data[7]) == 0
    forward_mask = stored_5 if replace_second else stored_6

    data[5] = stored_5 if replace_second else xor_mask
    data[6] = xor_mask if replace_second else stored_6

    for i in range(5):
        data[i] ^= forward_mask

    return bytes(data)


def _extract_bits(edges: list[tuple[bool, int]], start: int) -> list[int]:
    bits: list[int] = []
    i = start
    n = len(edges)
    while i + 1 < n:
        level1, dur1 = edges[i]
        level2, dur2 = edges[i + 1]
        if level1 == level2 or not _is_short(dur1) or not _is_short(dur2):
            break
        bits.append(1 if level1 else 0)
        i += 2
    return bits


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < 120


def decode_mazda_v0(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    edges = [(value > 0, abs(value)) for value in parts]
    n = len(edges)

    for start in range(n):
        bits = _extract_bits(edges, start)
        if len(bits) < _PREAMBLE_ONES + 8 + _BIT_LEN:
            continue

        pattern = 0
        ones = 0
        idx = 0
        synced = False
        while idx < len(bits):
            bit = bits[idx]
            idx += 1
            pattern = ((pattern << 1) | bit) & 0xFF
            if bit:
                ones += 1
            elif ones <= 15:
                ones = 0
                pattern = 0
                continue
            if pattern == _SYNC_BYTE and ones > 15:
                synced = True
                break
        if not synced or idx + _BIT_LEN > len(bits):
            continue

        value = 0
        for bit in bits[idx:idx + _BIT_LEN]:
            value = (value << 1) | bit
        raw = (~value) & _MASK64

        serial, button, counter = _decode_key(raw)
        if _calculate_checksum(serial, button, counter) != (raw & 0xFF):
            continue

        return {
            "protocol": "Mazda V0",
            "manufacturer": "Mazda",
            "key": raw,
            "bit_len": _BIT_LEN,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": counter,
            "button": button,
            "encrypted": False,
            "crc_ok": True,
        }

    return None


def _emit_byte(parts: list[int], value: int) -> None:
    for bit_index in range(7, -1, -1):
        bit = (value >> bit_index) & 1
        if bit:
            parts += [_TE_SHORT, -_TE_SHORT]
        else:
            parts += [-_TE_SHORT, _TE_SHORT]


def encode_with_key_mazda_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Mazda V0 (AM) frame carrying `key` as the 32-bit serial,
    under `counter` (masked to 20 bits). Always encodes button=1 (Lock)
    -- the _RollingProtocol interface has no button parameter. `te` is
    accepted for interface compatibility but unused: timings are fixed
    constants. Only the inner preamble segment (2x 0xFF + sync byte) is
    sent -- see module docstring for why the outer 12-byte one is dropped.
    """
    if bits not in (0, _BIT_LEN):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFFFF
    button = 1
    key_bytes = _encode_key(serial, button, counter)
    air_bytes = bytes((~b) & 0xFF for b in key_bytes)

    parts: list[int] = []
    _emit_byte(parts, 0xFF)
    _emit_byte(parts, 0xFF)
    _emit_byte(parts, _SYNC_BYTE)
    for b in air_bytes:
        _emit_byte(parts, b)
    _emit_byte(parts, _TAIL_BYTE)
    parts.append(-_GAP_US)

    return " ".join(str(p) for p in parts)
