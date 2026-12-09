"""Honda V1 — differential-Manchester rolling code (issue #248, ProtoPirate
port).

Ported from ProtoPirate's protocols/honda_v1.c. Unlike ford_v0.c, this
decoder's state machine is fully inline (no external manchester_decoder.c
dependency), so it's transliterated directly rather than re-derived:
_HondaV1Decoder below mirrors honda_v1_symbol/_add_bit/_commit line for
line. The encoder (_build_frame_edges) mirrors honda_v1_append_frame,
including its pp_emit_merge coalescing of adjacent same-level half-bit
pulses -- that merging is what turns the 12 fake alternating "preamble"
bits baked into every frame into the TE_LONG pulses the decoder's
Preamble state actually needs to arm itself (the real encoder's separate
180-edge SHORT-only preamble never produces a TE_LONG pulse at all, and
feeding its trailing gap resets the decoder before Data step is ever
reached -- those 180 edges exist for radio AGC settling, not framing).

Single-frame simplification (like chrysler_v0.py/ford_v0.py): the real
firmware sends 2 CRC variants x 2 repeats = 4 frames per press; this port
builds one frame with the first (of two valid) CRC nibbles, since
honda_v1_crc_valid() already accepts either.

Sub-TE_DELTA pulse pre-merging in the real feed() (coalescing RF jitter
blips under 400us into the surrounding pulse) is out of scope: synthetic
round-trip data never produces edges that small.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 1000
_TE_LONG = 2000
_TE_DELTA = 400
_TE_END = 3500
_BIT_COUNT = 68
_SERIAL_MASK = 0x0FFFFFFF
_COUNTER_MASK = 0xFFFF
_NIBBLE_MASK = 0x0F
_BUTTON_VALID_MASK = 0x701  # bits 0, 8, 9, 10
_FRAME_START = 12
_FRAME_SYMBOLS = 80
_FRAME_SYNC_DROP = 2
_FRAME_GAP_US = 5000
_PREAMBLE_PAIRS = 90

_BUTTON_CODES = {0: 0x00080808, 8: 0x00088888, 9: 0x00099190, 10: 0x000FA7A0}
_BUTTON_NAMES = {0: "Unlock", 8: "Lock", 9: "Trunk", 10: "Panic"}


def _button_valid(button: int) -> bool:
    if button > 10:
        return False
    return ((_BUTTON_VALID_MASK >> button) & 1) != 0


def _duration_is(duration: int, target: int) -> bool:
    return abs(duration - target) <= _TE_DELTA


def _crc_fold(v: int) -> int:
    lo = v & _NIBBLE_MASK
    hi = (v >> 4) & 0xFFFF
    s = lo if (hi & 1) else -lo
    out = (s - hi) & 7
    out |= ((v >> 3) & 1) << 3
    if ((v >> 1) & 1) and (((v >> 4) ^ (v >> 5)) & 1):
        out ^= 0x04
    return out & _NIBBLE_MASK


def _checksum_base(data: int) -> int:
    a = _crc_fold(data & _COUNTER_MASK)
    b = _crc_fold((data >> 40) & 0xFF)
    return (a ^ b ^ 1) & _NIBBLE_MASK


def _checksum_alternate(checksum: int) -> int:
    mask = 0x09
    if (checksum & 1) == 0:
        mask = 0x0B if (checksum & 2) else _NIBBLE_MASK
    return (checksum ^ mask) & _NIBBLE_MASK


def _checksum_wire_order(data: int) -> tuple[int, int]:
    checksum = _checksum_base(data)
    other = _checksum_alternate(checksum)
    if checksum & 0x08:
        return other, checksum
    return checksum, other


def _crc_valid(data: int, crc: int) -> bool:
    first, second = _checksum_wire_order(data)
    crc &= _NIBBLE_MASK
    return crc == first or crc == second


def _build_key(serial: int, button: int, counter: int) -> int:
    table = _BUTTON_CODES[button]
    low = ((table & _COUNTER_MASK) << 16) | (counter & _COUNTER_MASK)
    high = ((serial & _SERIAL_MASK) << 4) | (table >> 16)
    return (high << 32) | low


def _decode_fields(data: int) -> tuple[int, int, int]:
    low = data & 0xFFFFFFFF
    serial = (data >> 36) & _SERIAL_MASK
    button = (low >> 28) & _NIBBLE_MASK
    counter = low & _COUNTER_MASK
    return serial, button, counter


def _merge_append(entries: list[list], level: bool, duration: int) -> None:
    if entries and entries[-1][0] == level:
        entries[-1][1] += duration
    else:
        entries.append([level, duration])


def _build_frame_generated(frame: bytes) -> list[list]:
    generated: list[list] = []
    for bit_index in range(_FRAME_SYMBOLS):
        if bit_index >= _FRAME_START:
            data_index = (bit_index - _FRAME_START) >> 3
            shift = (11 - bit_index) & 0x07
            bit = (frame[data_index] >> shift) & 1
        else:
            bit = (~bit_index) & 1
        _merge_append(generated, bit != 0, _TE_SHORT)
        _merge_append(generated, bit == 0, _TE_SHORT)
    return generated


def _append_frame_edges(out: list[list], frame: bytes) -> None:
    generated = _build_frame_generated(frame)
    copy = generated[_FRAME_SYNC_DROP:]
    for level, duration in copy:
        out.append([level, duration])
    tail_level = not out[-1][0]
    out.append([tail_level, _TE_SHORT])
    if not tail_level:
        out.append([True, _TE_SHORT])
    out.append([False, _FRAME_GAP_US])


def encode_with_key_honda_v1(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Honda V1 frame carrying `key` as the 28-bit serial, under
    `counter` (masked to 16 bits). Always encodes button=8 (Lock) -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _BIT_COUNT):
        return None

    serial = int.from_bytes(key, "big") & _SERIAL_MASK
    button = 8
    data = _build_key(serial, button, counter)
    first, _second = _checksum_wire_order(data)

    frame = bytearray(9)
    raw = data.to_bytes(8, "big")
    frame[0:8] = raw
    frame[8] = (first << 4) & 0xFF

    edges: list[list] = []
    for _ in range(_PREAMBLE_PAIRS - 1):
        edges.append([True, _TE_SHORT])
        edges.append([False, _TE_SHORT])
    edges.append([True, _TE_SHORT])
    edges.append([False, _FRAME_GAP_US])

    _append_frame_edges(edges, bytes(frame))

    parts: list[int] = []
    for level, duration in edges:
        parts.append(duration if level else -duration)
    return " ".join(str(p) for p in parts)


class _HondaV1Decoder:
    """Transliteration of SubGhzProtocolDecoderHondaV1's symbol-level state
    machine (honda_v1_symbol/_add_bit/_commit), one (level, duration) edge
    at a time, matching the real firmware exactly."""

    RESET, PREAMBLE, DATA = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0
        self.preamble_has_long = False
        self.data_pending = False
        self.last_level = False
        self.bits: list[int] = []
        self.bit_count = 0
        self.result: dict | None = None

    def _state_reset(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0
        self.preamble_has_long = False
        self.data_pending = False
        self.last_level = False
        self.bits = []
        self.bit_count = 0

    def _add_bit(self, bit: bool) -> None:
        if self.bit_count > 75:
            return
        self.bits.append(1 if bit else 0)
        self.bit_count += 1

    def _commit(self) -> None:
        if self.bit_count < _BIT_COUNT:
            return
        shift_count = max(self.bit_count - _BIT_COUNT, 1)
        padded = self.bits + [0] * 96
        aligned = padded[shift_count:shift_count + _BIT_COUNT]

        data = 0
        for b in aligned[:64]:
            data = (data << 1) | b
        k2 = 0
        for b in aligned[64:68]:
            k2 = (k2 << 1) | b

        serial, button, counter = _decode_fields(data)
        if not _button_valid(button):
            return
        self.result = {
            "protocol": "Honda V1",
            "manufacturer": "Honda",
            "key": data,
            "bit_len": _BIT_COUNT,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": counter,
            "button": button,
            "encrypted": False,
            "crc_ok": _crc_valid(data, k2),
        }

    def symbol(self, level: bool, duration: int) -> None:
        sh = _duration_is(duration, _TE_SHORT)
        lg = _duration_is(duration, _TE_LONG)

        if not sh and not lg:
            if (not level) and duration > _TE_END and self.step == self.DATA:
                self._commit()
            self._state_reset()
            return

        if self.step == self.RESET:
            if level:
                self.step = self.PREAMBLE
                self.preamble_count = 1
                self.last_level = level
            return

        if self.step == self.PREAMBLE:
            if lg:
                self.preamble_count = min(self.preamble_count + 1, 0xFF)
                self.preamble_has_long = True
                self.last_level = level
                return
            if sh:
                if self.preamble_has_long and self.preamble_count > 5:
                    self.step = self.DATA
                    self.bit_count = 0
                    self.bits = []
                    self.data_pending = True
                    self.last_level = level
                    return
                self.preamble_count = min(self.preamble_count + 1, 0xFF)
                self.last_level = level
                return
            self._state_reset()
            return

        # step == DATA
        if sh:
            if self.data_pending:
                self._add_bit(level)
                self.data_pending = False
                self.last_level = level
                return
            self.data_pending = True
            self.last_level = level
        else:
            if self.data_pending:
                self._add_bit(level)
            else:
                self._add_bit(self.last_level)
            self.last_level = level


def decode_honda_v1(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _HondaV1Decoder()
    for value in parts:
        decoder.symbol(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None
