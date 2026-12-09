"""Kia V1 — Manchester rolling code (issue #249, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v1.c. Its encoder (unlike Ford V0)
never merges adjacent same-level half-bit pulses -- every bit is always
two explicit TE_SHORT edges (level=bit, then level=!bit), so no TE_LONG
pulse ever appears in the data section. Decoding a bit is therefore just
reading the level of the first edge of each such pair; the generic
manchester_advance() state table (external, unavailable here) isn't
needed, unlike Ford V0 where the encoder's own merging made a literal
mark/space derivation necessary instead.

_KiaV1Decoder.feed() is otherwise a direct transliteration of
kia_protocol_decoder_v1_feed, preamble state included (the preamble's
long-pulse counting must happen in the exact order found there: a failed
LONG/LONG check first speculatively resets to Reset, then the very next
`if header_count > 70` check can still fire and override it back to
DecodeData -- that's not a redundant no-op, it's how the C code detects
"the preamble just ended" without a dedicated state).

As with chrysler_v0/ford_v0/honda_v1, this protocol seeds its top data
bit as a synthetic, always-1 bit before any Manchester bit is decoded
(subghz_protocol_blocks_add_bit(&decoder, 1) on the Reset->DecodeData
transition) -- it carries no information, encode_with_key_kia_v1() does
not need to construct it.

Single frame per call (real firmware sends 3 bursts 25ms apart; either
one alone is fully decodable).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 800
_TE_LONG = 1600
_TE_DELTA = 200
_HEADER_PULSES = 90
_INTER_BURST_GAP_US = 25000
_DATA_BITS = 56  # 57 total minus the synthetic leading 1
_BIT_LEN = 57

_BUTTON_NAMES = {0x1: "Close", 0x2: "Open", 0x3: "Boot"}


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _crc4(char_data: list[int], offset: int) -> int:
    crc = 0
    for b in char_data:
        crc ^= (b & 0x0F) ^ (b >> 4)
    return (crc + offset) & 0x0F


def _char_data(serial: int, button: int, cnt_low: int, cnt_high: int) -> list[int]:
    return [
        (serial >> 24) & 0xFF, (serial >> 16) & 0xFF, (serial >> 8) & 0xFF, serial & 0xFF,
        button, cnt_low, cnt_high,
    ]


def _decode_fields(data57: int) -> tuple[int, int, int, int]:
    serial = (data57 >> 24) & 0xFFFFFFFF
    button = (data57 >> 16) & 0xFF
    cnt = (((data57 >> 4) & 0xF) << 8) | ((data57 >> 8) & 0xFF)
    crc = data57 & 0xF
    return serial, button, cnt, crc


class _KiaV1Decoder:
    RESET, CHECK_PREAMBLE, DECODE_DATA = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.pending_level: bool | None = None
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.pending_level = None

    def _commit(self) -> None:
        data57 = self.decode_data & ((1 << _BIT_LEN) - 1)
        serial, button, cnt, crc = _decode_fields(data57)
        cnt_low = cnt & 0xFF
        cnt_high = (cnt >> 8) & 0xF
        expected_crc = _crc4(_char_data(serial, button, cnt_low, cnt_high), 1)

        self.result = {
            "protocol": "Kia V1",
            "manufacturer": "Kia",
            "key": data57,
            "bit_len": _BIT_LEN,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": cnt,
            "button": button,
            "encrypted": False,
            "crc_ok": crc == expected_crc,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_long(duration):
                self.step = self.CHECK_PREAMBLE
                self.te_last = duration
                self.header_count = 0
                self.decode_data = 0
                self.decode_count_bit = 0
            return

        if self.step == self.CHECK_PREAMBLE:
            if not level:
                if _is_long(duration) and _is_long(self.te_last):
                    self.header_count += 1
                    self.te_last = duration
                else:
                    self.step = self.RESET
            if self.header_count > 70:
                if (not level) and _is_short(duration) and _is_long(self.te_last):
                    self.decode_count_bit = 1
                    self.decode_data = 1
                    self.header_count = 0
                    self.step = self.DECODE_DATA
                    self.pending_level = None
            return

        # step == DECODE_DATA
        if not _is_short(duration) and not _is_long(duration):
            self._reset()
            return

        if self.pending_level is None:
            self.pending_level = level
            return

        bit = 1 if self.pending_level else 0
        self.decode_data = (self.decode_data << 1) | bit
        self.decode_count_bit += 1
        self.pending_level = None

        if self.decode_count_bit == _BIT_LEN:
            self._commit()
            self._reset()


def decode_kia_v1(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV1Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def encode_with_key_kia_v1(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Kia V1 burst carrying `key` as the 32-bit serial, under
    `counter` (masked to 12 bits). Always encodes button=1 (Close) -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _BIT_LEN):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFFFF
    button = 1
    cnt = counter & 0xFFF
    cnt_low = cnt & 0xFF
    cnt_high = (cnt >> 8) & 0xF

    crc = _crc4(_char_data(serial, button, cnt_low, cnt_high), 1)
    data56 = (serial << 24) | (button << 16) | (cnt_low << 8) | (cnt_high << 4) | crc

    parts: list[int] = []
    for _ in range(_HEADER_PULSES):
        parts += [-_TE_LONG, _TE_LONG]
    parts += [-_TE_SHORT]

    for shift in range(_DATA_BITS - 1, -1, -1):
        bit = (data56 >> shift) & 1
        if bit:
            parts += [_TE_SHORT, -_TE_SHORT]
        else:
            parts += [-_TE_SHORT, _TE_SHORT]

    return " ".join(str(p) for p in parts)
