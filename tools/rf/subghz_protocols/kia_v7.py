"""Kia V7 -- cleartext rolling code (issue #266, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v7.c. Unlike the other Kia
modules in this registry, V7 has no manufacturer-key cipher at all --
serial, button and counter are plain bits inside a CRC8-protected
64-bit frame, gated on a fixed header byte (0x4C). No keystore
departure is needed here: decode_kia_v7() returns real serial/button/
counter directly, or None if the header or CRC check fails (the real
decoder's own strict gate, ported as-is).

Bit encoding is the same "plain TE_SHORT Manchester pair per bit"
scheme as kia_v2.c/kia_v5.c/kia_v6.c, so this port reuses kia_v5.py's
`_manchester_advance` (the real `lib/toolbox/manchester_decoder.c`
table) rather than re-deriving it.

The real encoder emits level/duration pairs via plain, non-merging
`level_duration_make` calls (same as kia_v2.c/kia_v3_v4.c/kia_v5.c/
kia_v6.c), so adjacent same-level entries that are physically
impossible on real RF must be merged before decoding -- same global
merge pass as kia_v5.py/kia_v6.py. The merge is load-bearing here: the
preamble's final short pair ends with a LOW-short and is immediately
followed by a single standalone HIGH-short "trigger" edge with no long
pulse anywhere in the raw buffer by itself -- only once that lone
HIGH-short edge merges with an adjacent same-level data-bit edge
somewhere in the real bitstream does a genuine HIGH-TE_LONG edge appear
for `KiaV7DecoderStepPreamble`'s "is_long and preamble_count>15"
trigger to fire. Confirmed by round-trip decode of the encoder's own
output rather than hand-traced bit by bit.

The real decoder's DATA state has one more quirk worth noting: on a
genuinely invalid (neither TE_SHORT nor TE_LONG) duration mid-frame, it
does *not* reset the parser step at all -- it simply skips that edge
(no Manchester call, no state change) and keeps waiting in DATA. This
port reproduces that literally; a caller feeding noise mid-frame will
just stall rather than ever get a second chance via RESET, exactly
like the original firmware.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse
from tools.rf.subghz_protocols.kia_v0 import _crc8_poly
from tools.rf.subghz_protocols.kia_v5 import (
    _MANCHESTER_LONG_HIGH,
    _MANCHESTER_LONG_LOW,
    _MANCHESTER_RESET_STATE,
    _MANCHESTER_SHORT_HIGH,
    _MANCHESTER_SHORT_LOW,
    _manchester_advance,
)

_TE_SHORT = 250
_TE_LONG = 500
_TE_DELTA = 100
_BIT_COUNT = 64
_PREAMBLE_PAIRS = 0x13F
_TAIL_PREAMBLE_PAIRS = 0x0F
_PREAMBLE_MIN_PAIRS = 16
_HEADER = 0x4C
_TAIL_GAP = 0x7D0

_BUTTON_NAMES = {0x01: "Lock", 0x02: "Unlock", 0x03: "Trunk", 0x08: "Trunk"}


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button, "??")


def _crc8(data: bytes) -> int:
    return _crc8_poly(data, poly=0x7F, init=0x4C)


def decode_key(data: int) -> dict:
    """kia_v7_decode_key_common, transliterated exactly. `data` is a
    64-bit big-endian word (the already-complemented decoder candidate,
    or a plain encoded key)."""
    raw = data.to_bytes(8, "big")

    serial = (raw[3] << 20) | (raw[4] << 12) | (raw[5] << 4) | (raw[6] >> 4)
    counter = (raw[1] << 8) | raw[2]
    button = raw[6] & 0x0F
    crc_calc = _crc8(raw[:7])
    crc_pkt = raw[7]

    return {
        "serial": serial & 0x0FFFFFFF,
        "button": button,
        "counter": counter,
        "fixed_high_byte": raw[0],
        "crc_calculated": crc_calc,
        "crc_raw": crc_pkt,
        "crc_valid": crc_calc == crc_pkt,
    }


def encode_key(fixed_high_byte: int, serial: int, button: int, counter: int) -> int:
    """kia_v7_encode_key, transliterated exactly. Returns a 64-bit
    big-endian word ready for `_RollingProtocol`'s key-based encoder,
    with its own CRC8 already embedded."""
    serial &= 0x0FFFFFFF
    button &= 0x0F

    raw = bytearray(8)
    raw[0] = fixed_high_byte & 0xFF
    raw[1] = (counter >> 8) & 0xFF
    raw[2] = counter & 0xFF
    raw[3] = (serial >> 20) & 0xFF
    raw[4] = (serial >> 12) & 0xFF
    raw[5] = (serial >> 4) & 0xFF
    raw[6] = ((serial & 0x0F) << 4) | button
    raw[7] = _crc8(bytes(raw[:7]))

    return int.from_bytes(raw, "big")


class _KiaV7Decoder:
    RESET, PREAMBLE, SYNC_LOW, DATA = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.preamble_count = 0
        self.manchester_state = _MANCHESTER_RESET_STATE
        self.decoded_data = 0
        self.bit_count = 0
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.decoded_data = 0
        self.bit_count = 0

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_short(duration):
                self.step = self.PREAMBLE
                self.te_last = duration
                self.preamble_count = 0
                self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)
            return

        if self.step == self.PREAMBLE:
            if level:
                if _is_long(duration) and _is_short(self.te_last):
                    if self.preamble_count > _PREAMBLE_MIN_PAIRS - 1:
                        self.decoded_data = 0
                        self.bit_count = 0
                        self.preamble_count = 0
                        for synthetic_bit in (1, 0, 1, 1):
                            self.decoded_data = (self.decoded_data << 1) | synthetic_bit
                            self.bit_count += 1
                        self.te_last = duration
                        self.step = self.SYNC_LOW
                    else:
                        self._reset()
                elif _is_short(duration):
                    self.te_last = duration
                else:
                    self._reset()
            else:
                if _is_short(duration) and _is_short(self.te_last):
                    self.preamble_count += 1
                else:
                    self._reset()
            return

        if self.step == self.SYNC_LOW:
            if not level and _is_short(duration) and _is_long(self.te_last):
                self.te_last = duration
                self.step = self.DATA
            return

        # step == DATA
        if _is_short(duration):
            event = _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
            valid = True
        elif _is_long(duration):
            event = _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
            valid = True
        else:
            valid = False

        if valid:
            self.manchester_state, got_bit, bit = _manchester_advance(self.manchester_state, event)
            if got_bit:
                self.decoded_data = ((self.decoded_data << 1) | (1 if bit else 0)) & 0xFFFFFFFFFFFFFFFF
                self.bit_count += 1

        if self.bit_count != _BIT_COUNT:
            return

        candidate = (~self.decoded_data) & 0xFFFFFFFFFFFFFFFF
        header = (candidate >> 56) & 0xFF

        if header == _HEADER:
            fields = decode_key(candidate)
            if fields["crc_valid"]:
                self.result = {
                    "protocol": "Kia V7",
                    "manufacturer": "Kia",
                    "bit_len": _BIT_COUNT,
                    "te": _TE_SHORT,
                    "key": candidate,
                    "serial": fields["serial"],
                    "button": fields["button"],
                    "button_name": button_name(fields["button"]),
                    "counter": fields["counter"],
                    "crc": fields["crc_raw"],
                }

        self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)
        self._reset()


def decode_kia_v7(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV7Decoder()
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


def _append_frame(data: int, bit_count: int, preamble_pairs: int) -> list[int]:
    parts: list[int] = []
    for _ in range(preamble_pairs):
        parts += [_TE_SHORT, -_TE_SHORT]

    parts.append(_TE_SHORT)

    for bit_index in range(bit_count - 1, -1, -1):
        value = bool((data >> bit_index) & 1)
        if value:
            parts += [_TE_SHORT, -_TE_SHORT]
        else:
            parts += [-_TE_SHORT, _TE_SHORT]

    parts += [_TE_SHORT, -_TAIL_GAP]
    return parts


def encode_with_key_kia_v7(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build two Kia V7 frames (full preamble, then a short tail
    preamble repeat) carrying `key`'s leading 4 bytes as the 28-bit
    serial. Always encodes button=1 (Lock) and the fixed header byte
    0x4C -- the _RollingProtocol interface has no button parameter and
    the header is a protocol constant, not a secret. `te` is accepted
    for interface compatibility but unused: timings are fixed
    constants.
    """
    if bits not in (0, _BIT_COUNT):
        return None
    if len(key) < 4:
        return None

    serial = int.from_bytes(key[:4], "big") & 0x0FFFFFFF
    button = 1
    counter &= 0xFFFF

    data = encode_key(_HEADER, serial, button, counter)

    parts = _append_frame(data, _BIT_COUNT, _PREAMBLE_PAIRS)
    parts += _append_frame(data, _BIT_COUNT, _TAIL_PREAMBLE_PAIRS)

    return " ".join(str(p) for p in _merged(parts))
