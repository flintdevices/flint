"""Honda Static -- decode-only-shaped cleartext protocol with a cell/run
based framer, not the usual Manchester FSM (issue #270, ProtoPirate
port).

Ported from ProtoPirate's protocols/honda_static.c. No cipher: button
(4 bits), serial (28 bits), counter (24 bits) and an 8-bit XOR
checksum pack into a plain 64-bit word. There is no rolling-code key
involved at all -- "rolling" here just means the counter increments on
the transmitter, same shape as Ford V3's cleartext paths.

The real decoder buffers raw demodulated symbols (one bit per short
pulse, two repeated bits per long pulse -- a run-length cell expansion,
same idea as fiat_v2.py/ford_v3.py's cell paths) until an
out-of-tolerance duration ends the run, then scans for the end of the
alternating preamble (a stretch of >19 consecutive symbol transitions,
*then* a steady run) and Manchester-packs the next 64 bits from there.
Resync-on-equal-pair (`if a == b: pos++; continue`) lets the decoder
recover from a single dropped/duplicated symbol without losing frame
alignment -- ported exactly, not simplified.

Two independent validations are tried on every packed frame: the
bits read forward, and (only when the first attempt wasn't already
seeded as "inverted") the same 64 bits with every byte's bits
individually reversed (`pp_reverse_bits8`) -- a robustness fallback for
captures that came in MSB/LSB-swapped. The reverse path does **not**
re-check the checksum at all (an origin-firmware quirk ported as-is,
not a port oversight) -- only the button/serial validity gates apply
there.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_BIT_COUNT = 64
_MIN_SYMBOLS = 36
_SHORT_BASE_US = 28
_SHORT_SPAN_US = 70
_LONG_BASE_US = 61
_LONG_SPAN_US = 130
_SYNC_TIME_US = 700
_ELEMENT_TIME_US = 63
_SYMBOL_CAPACITY = 512
_PREAMBLE_ALTERNATING_COUNT = 160
_PREAMBLE_MAX_TRANSITIONS = 19

_VALID_BUTTON_BITS = 0x336  # bit N set <=> button N is valid, N in 0..9

_BUTTON_NAMES = {
    1: "Lock",
    2: "Unlock",
    3: "Unknown",
    4: "Trunk",
    5: "Remote Start",
    6: "Unknown",
    7: "Unknown",
    8: "Panic",
    9: "Lock x2",
}


def button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button, "Unknown")


def _is_valid_button(button: int) -> bool:
    if button > 9:
        return False
    return ((_VALID_BUTTON_BITS >> button) & 1) != 0


def _is_valid_serial(serial: int) -> bool:
    return serial != 0 and serial != 0x0FFFFFFF


def _reverse_bits8(value: int) -> int:
    out = 0
    for i in range(8):
        out |= ((value >> i) & 1) << (7 - i)
    return out


def _get_bits(data: bytes, start: int, count: int) -> int:
    value = 0
    for i in range(count):
        bit_index = start + i
        byte = data[bit_index >> 3]
        shift = (~bit_index) & 0x07
        value = (value << 1) | ((byte >> shift) & 1)
    return value


def _set_bits(data: bytearray, start: int, count: int, value: int) -> None:
    for i in range(count):
        bit_index = start + i
        byte_index = bit_index >> 3
        shift = (~bit_index) & 0x07
        mask = 1 << shift
        bit = (value >> (count - 1 - i)) & 1
        if bit:
            data[byte_index] |= mask
        else:
            data[byte_index] &= (~mask) & 0xFF


def _validate_forward(packet: bytes) -> dict | None:
    """honda_static_validate_forward_packet, transliterated exactly."""
    button = _get_bits(packet, 0, 4)
    serial = _get_bits(packet, 4, 28)
    counter = _get_bits(packet, 32, 24)
    checksum = _get_bits(packet, 56, 8)

    calc = 0
    for b in packet[:7]:
        calc ^= b

    if checksum != calc:
        return None
    if not _is_valid_button(button):
        return None
    if not _is_valid_serial(serial):
        return None

    return {"button": button, "serial": serial, "counter": counter, "checksum": checksum}


def _validate_reverse(packet: bytes) -> dict | None:
    """honda_static_validate_reverse_packet, transliterated exactly --
    note the checksum is computed but never compared against anything."""
    reversed_bytes = bytes(_reverse_bits8(b) for b in packet)

    button = _get_bits(reversed_bytes, 0, 4)
    serial = _get_bits(reversed_bytes, 4, 28)
    counter = _get_bits(reversed_bytes, 32, 24)

    checksum = 0
    for b in reversed_bytes[:7]:
        checksum ^= b

    if not _is_valid_button(button):
        return None
    if not _is_valid_serial(serial):
        return None

    return {"button": button, "serial": serial, "counter": counter, "checksum": checksum}


def _manchester_pack_64(symbols: list[int], start_pos: int, inverted: bool) -> bytes | None:
    """honda_static_manchester_pack_64, transliterated exactly."""
    packet = bytearray(9)
    pos = start_pos
    bit_count = 0
    n = len(symbols)

    while pos + 1 < n and bit_count < _BIT_COUNT:
        a, b = symbols[pos], symbols[pos + 1]
        if a == b:
            pos += 1
            continue

        bit = (a == 0 and b == 1) if inverted else (a == 1 and b == 0)
        if bit:
            packet[bit_count >> 3] |= 1 << ((~bit_count) & 0x07)
        bit_count += 1
        pos += 2

    if bit_count < _BIT_COUNT:
        return None
    return bytes(packet)


def _parse_symbols(symbols: list[int], inverted: bool) -> dict | None:
    """honda_static_parse_symbols, transliterated exactly."""
    count = len(symbols)
    index = 1
    transitions = 0

    while index < count:
        if symbols[index] != symbols[index - 1]:
            transitions += 1
        else:
            if transitions > _PREAMBLE_MAX_TRANSITIONS:
                break
            transitions = 0
        index += 1

    if index >= count:
        return None

    while index + 1 < count and symbols[index] == symbols[index + 1]:
        index += 1

    data_start = index
    packet = _manchester_pack_64(symbols, data_start, inverted)
    if packet is None:
        return None

    decoded = _validate_forward(packet)
    if decoded is not None:
        return decoded

    if inverted:
        return None

    return _validate_reverse(packet)


def _is_short(duration: int) -> bool:
    return _SHORT_BASE_US <= duration <= _SHORT_BASE_US + _SHORT_SPAN_US


def _is_long(duration: int) -> bool:
    return _LONG_BASE_US <= duration <= _LONG_BASE_US + _LONG_SPAN_US


class _HondaStaticDecoder:
    def __init__(self) -> None:
        self.symbols: list[int] = []
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return

        sym = 1 if level else 0

        if _is_short(duration):
            if len(self.symbols) < _SYMBOL_CAPACITY:
                self.symbols.append(sym)
            return

        if _is_long(duration):
            if len(self.symbols) + 2 <= _SYMBOL_CAPACITY:
                self.symbols.append(sym)
                self.symbols.append(sym)
            return

        if len(self.symbols) >= _MIN_SYMBOLS:
            decoded = _parse_symbols(self.symbols, True)
            if decoded is None:
                decoded = _parse_symbols(self.symbols, False)
            if decoded is not None:
                self.result = {
                    "protocol": "Honda Static",
                    "manufacturer": "Honda",
                    "bit_len": _BIT_COUNT,
                    "te": _ELEMENT_TIME_US,
                    "serial": decoded["serial"],
                    "button": decoded["button"],
                    "button_name": button_name(decoded["button"]),
                    "counter": decoded["counter"],
                    "checksum": decoded["checksum"],
                    "encrypted": False,
                }

        self.symbols = []


def decode_honda_static(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _HondaStaticDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def _merged(parts: list[int]) -> list[int]:
    out: list[int] = []
    for value in parts:
        if out and (out[-1] > 0) == (value > 0):
            out[-1] += value
        else:
            out.append(value)
    return out


def encode_with_key_honda_static(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Honda Static frame carrying `key`'s leading 4 bytes
    (masked to 28 bits, and away from the two reserved sentinel
    values) as the serial and `counter` (masked to 24 bits) as the
    rolling counter. Always encodes button=1 (Lock) -- the
    `_RollingProtocol` interface has no button parameter. `te` is
    accepted for interface compatibility but unused: timings are fixed
    constants.
    """
    if bits not in (0, _BIT_COUNT):
        return None
    if len(key) < 4:
        return None

    serial = int.from_bytes(key[:4], "big") & 0x0FFFFFFF
    if serial == 0:
        serial = 1
    if serial == 0x0FFFFFFF:
        serial = 0x0FFFFFFE
    button = 1
    counter &= 0xFFFFFF

    packet = bytearray(8)
    _set_bits(packet, 0, 4, button)
    _set_bits(packet, 4, 28, serial)
    _set_bits(packet, 32, 24, counter)
    checksum = 0
    for b in packet[:7]:
        checksum ^= b
    _set_bits(packet, 56, 8, checksum)

    parts: list[int] = [_SYNC_TIME_US]

    for i in range(_PREAMBLE_ALTERNATING_COUNT):
        level = (i & 1) != 0
        parts.append(_ELEMENT_TIME_US if level else -_ELEMENT_TIME_US)

    for bit_index in range(_BIT_COUNT):
        value = (packet[bit_index >> 3] >> ((~bit_index) & 0x07)) & 1
        parts.append(-_ELEMENT_TIME_US if value else _ELEMENT_TIME_US)
        parts.append(_ELEMENT_TIME_US if value else -_ELEMENT_TIME_US)

    last_bit = packet[7] & 1
    parts.append(-_SYNC_TIME_US if last_bit else _SYNC_TIME_US)

    return " ".join(str(p) for p in _merged(parts))
