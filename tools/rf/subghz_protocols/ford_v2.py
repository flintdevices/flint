"""Ford V2 -- simple cleartext replay protocol (issue #268, ProtoPirate
port).

Ported from ProtoPirate's protocols/ford_v2.c. Unlike Ford V1, this
module has no scrambling and no keystore-gated cipher at all: serial,
button and a 16-bit counter are read straight off the wire once the
16-bit sync word (bytes 0x7F, 0xA7) is matched. A single parity bit
(top bit of raw byte 7, derived from the button byte) is written by
the encoder but -- exactly as the origin firmware does -- is never
checked back by the decoder's `structure_ok` gate, so this port
doesn't check it either.

The 104-bit frame's first logical bit is never sent through the
Manchester data loop: it rides on the lone LOW-long "sync trigger"
pulse that ends the preamble (mirrors the forced-state-override
pattern already used by Ford V1's sync buffering), and the real
firmware's `ford_v2_decoder_sync_feed_event` collects the first 16
Manchester-decoded bits (this trigger bit plus 15 more) to confirm the
inverted sync word before ever entering the byte-assembly DATA step.
`manchester_advance`'s natural output is the bit-complement of what
the encoder fed in (same table-level inversion seen throughout this
whole protocol family); the DATA step applies its own `not` to recover
the true bit, while the SYNC step deliberately leaves it inverted and
compares against the pre-complemented 16-bit constant -- both ported
exactly as the origin does, not re-derived.

Same physical-merge requirement as every sibling module: adjacent
same-level entries must be merged before decoding.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse
from tools.rf.subghz_protocols.kia_v5 import (
    _MANCHESTER_LONG_HIGH,
    _MANCHESTER_LONG_LOW,
    _MANCHESTER_MID0,
    _MANCHESTER_RESET_STATE,
    _MANCHESTER_SHORT_HIGH,
    _MANCHESTER_SHORT_LOW,
    _manchester_advance,
)

_TE_SHORT = 200
_TE_LONG = 400
_TE_DELTA = 260
_INTER_BURST_GAP_US = 15000
_PREAMBLE_MIN = 64
_DATA_BITS = 104
_DATA_BYTES = 13

_SYNC_0 = 0x7F
_SYNC_1 = 0xA7
_SYNC_BITS = 16
_POST_SYNC_DECODE_COUNT_BIT = 16
_SYNC_SHIFT16_INV = (~((_SYNC_0 << 8) | _SYNC_1)) & 0xFFFF

_ENC_TE_SHORT = 240
_ENC_PREAMBLE_PAIRS = 70
_ENC_SYNC_LO_US = 476

_BUTTON_NAMES = {0x10: "Lock", 0x11: "Unlock", 0x13: "Trunk", 0x14: "Panic", 0x15: "RemoteStart"}


def button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button, "Unknown")


def _button_is_valid(button: int) -> bool:
    return button in _BUTTON_NAMES


def _parity(value: int) -> int:
    parity = 0
    while value:
        parity ^= value & 1
        value >>= 1
    return parity


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _extract_from_raw(k: bytearray) -> dict | None:
    """ford_v2_decoder_extract_from_raw + the structure_ok gate from
    ford_v2_decoder_commit_frame, transliterated exactly."""
    serial = (k[2] << 24) | (k[3] << 16) | (k[4] << 8) | k[5]
    btn = k[6]
    counter16 = (((k[7] & 0x7F) << 9) | (k[8] << 1) | (k[9] >> 7)) & 0xFFFF
    tail31 = (((k[9] & 0x7F) << 24) | (k[10] << 16) | (k[11] << 8) | k[12]) & 0x7FFFFFFF

    structure_ok = True
    if k[0] != _SYNC_0:
        structure_ok = False
    if k[1] != _SYNC_1:
        structure_ok = False
    if not _button_is_valid(k[6]):
        structure_ok = False
    if (k[7] & 0x7F) != ((counter16 >> 9) & 0x7F):
        structure_ok = False
    if k[8] != ((counter16 >> 1) & 0xFF):
        structure_ok = False
    if ((k[9] >> 7) & 1) != (counter16 & 1):
        structure_ok = False

    if not structure_ok:
        return None

    return {
        "protocol": "Ford V2",
        "manufacturer": "Ford",
        "bit_len": _DATA_BITS,
        "te": _TE_SHORT,
        "serial": serial,
        "button": btn,
        "button_name": button_name(btn),
        "counter": counter16,
        "tail31": tail31,
    }


class _FordV2Decoder:
    RESET, PREAMBLE, SYNC, DATA = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0
        self.manchester_state = _MANCHESTER_RESET_STATE

        self.raw_bytes = bytearray(_DATA_BYTES)
        self.byte_count = 0

        self.decode_data = 0
        self.decode_count_bit = 0

        self.sync_shift = 0
        self.sync_bit_count = 0

        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0
        self.byte_count = 0
        self.raw_bytes = bytearray(_DATA_BYTES)
        self.decode_data = 0
        self.decode_count_bit = 0
        self.sync_shift = 0
        self.sync_bit_count = 0
        self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)

    def _event(self, level: bool, duration: int) -> int | None:
        if _is_short(duration):
            return _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
        if _is_long(duration):
            return _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
        return None

    def _enter_sync_from_preamble(self, level: bool, duration: int) -> None:
        self.step = self.SYNC
        self.decode_data = 0
        self.decode_count_bit = 0
        self.byte_count = 0
        self.sync_shift = 0
        self.sync_bit_count = 0
        self.raw_bytes = bytearray(_DATA_BYTES)
        self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)

        event = self._event(level, duration)
        if event is None:
            self._reset()
            return
        if event in (_MANCHESTER_SHORT_LOW, _MANCHESTER_LONG_LOW):
            self.manchester_state = _MANCHESTER_MID0
        self._feed_event(event)

    def _sync_feed_event(self, event: int) -> bool:
        self.manchester_state, got_bit, bit = _manchester_advance(self.manchester_state, event)
        if not got_bit:
            return False
        self.sync_shift = ((self.sync_shift << 1) | (1 if bit else 0)) & 0xFFFF
        if self.sync_bit_count < _SYNC_BITS:
            self.sync_bit_count += 1
        return self.sync_bit_count >= _SYNC_BITS and self.sync_shift == _SYNC_SHIFT16_INV

    def _sync_enter_data(self) -> None:
        self.raw_bytes = bytearray(_DATA_BYTES)
        self.raw_bytes[0] = _SYNC_0
        self.raw_bytes[1] = _SYNC_1
        self.byte_count = 2
        self.step = self.DATA
        self.decode_data = 0
        self.decode_count_bit = _POST_SYNC_DECODE_COUNT_BIT

    def _feed_event(self, event: int) -> None:
        if self.step == self.SYNC:
            if self._sync_feed_event(event):
                self._sync_enter_data()
            return

        self.manchester_state, got_bit, bit = _manchester_advance(self.manchester_state, event)
        if not got_bit:
            return
        if self.step != self.DATA:
            return

        data_bit = not bit
        self.decode_data = ((self.decode_data << 1) | (1 if data_bit else 0)) & 0xFF
        self.decode_count_bit += 1

        if self.decode_count_bit & 7 == 0:
            if self.byte_count < _DATA_BYTES:
                self.raw_bytes[self.byte_count] = self.decode_data & 0xFF
                self.byte_count += 1
            self.decode_data = 0
            if self.byte_count == _DATA_BYTES:
                self.result = _extract_from_raw(self.raw_bytes)
                self._reset()

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if _is_short(duration):
                self.preamble_count = 1
                self.step = self.PREAMBLE
            return

        if self.step == self.PREAMBLE:
            if _is_short(duration):
                self.preamble_count += 1
            elif not level and _is_long(duration):
                if self.preamble_count >= _PREAMBLE_MIN:
                    self._enter_sync_from_preamble(level, duration)
                else:
                    self._reset()
            else:
                self._reset()
            return

        # step in (SYNC, DATA)
        event = self._event(level, duration)
        if event is not None:
            self._feed_event(event)
            return

        self._reset()


def decode_ford_v2(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _FordV2Decoder()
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


def encode_with_key_ford_v2(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Ford V2 frame carrying `key`'s leading 4 bytes as the
    32-bit serial and `counter` as the 16-bit rolling counter. Always
    encodes button=0x10 (Lock) and tail31=0 -- the `_RollingProtocol`
    interface has no button/tail parameter. `te` is accepted for
    interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _DATA_BITS):
        return None
    if len(key) < 4:
        return None

    serial = int.from_bytes(key[:4], "big")
    button = 0x10
    counter &= 0xFFFF
    tail31 = 0

    raw = bytearray(_DATA_BYTES)
    raw[0] = _SYNC_0
    raw[1] = _SYNC_1
    raw[2] = (serial >> 24) & 0xFF
    raw[3] = (serial >> 16) & 0xFF
    raw[4] = (serial >> 8) & 0xFF
    raw[5] = serial & 0xFF
    raw[6] = button
    raw[7] = ((_parity(button) << 7) | ((counter >> 9) & 0x7F)) & 0xFF
    raw[8] = (counter >> 1) & 0xFF
    raw[9] = (((counter & 1) << 7) | ((tail31 >> 24) & 0x7F)) & 0xFF
    raw[10] = (tail31 >> 16) & 0xFF
    raw[11] = (tail31 >> 8) & 0xFF
    raw[12] = tail31 & 0xFF

    parts: list[int] = []
    for _ in range(_ENC_PREAMBLE_PAIRS):
        parts += [-_ENC_TE_SHORT, _ENC_TE_SHORT]

    parts += [-_ENC_SYNC_LO_US, _ENC_TE_SHORT]

    for bit_pos in range(1, _DATA_BITS):
        byte_idx = bit_pos // 8
        bit_idx = 7 - (bit_pos % 8)
        bit = (raw[byte_idx] >> bit_idx) & 1
        if bit:
            parts += [_ENC_TE_SHORT, -_ENC_TE_SHORT]
        else:
            parts += [-_ENC_TE_SHORT, _ENC_TE_SHORT]

    return " ".join(str(p) for p in _merged(parts))
