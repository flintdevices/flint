"""Subaru — PPM rolling code (issue #251, ProtoPirate port).

Ported from ProtoPirate's protocols/subaru.c. Fully self-contained PPM
framing (no Manchester, no external library dependency): each bit is a
(LOW edge, HIGH edge) pair whose *combination* of short/long durations
encodes the bit (bit=1 is LOW=long+HIGH=short; bit=0 is the reverse) --
_SubaruDecoder.feed() transliterates
subghz_protocol_decoder_subaru_feed's five-state machine (Reset ->
CheckPreamble -> FoundGap -> FoundSync -> SaveDuration, the last two
ping-ponging once per bit) directly.

subaru_decode_fields_exact()/_encode_count() -- the LFSR-like 24-bit
rotate-and-XOR scheme hiding the rolling counter inside the key bytes --
are ported byte-for-byte, trusting the upstream pair rather than
re-deriving it (they're already a tested complementary pair there). The
only porting subtlety is C's `(uint8_t)(~x >> n)` on a uint8_t promoted
to a 32-bit signed int before the shift (arithmetic/sign-extending):
Python's native `~x >> n` on a small non-negative x produces the same
low 8 bits after `& 0xFF` (both are two's-complement floor-shifts; they
only disagree in bits that get truncated away here), so no special
handling is needed beyond masking to 8 bits where the C source does.

Byte 0 (button in its low nibble) is NOT a free field: decode's validity
check requires the *whole* byte to equal rotate(serial, lo) ^ lo (true
automatically for a real capture, whose byte 0 came from a genuine fob
already satisfying it). encode_with_key_subaru() derives it instead of
choosing it -- see that function's docstring.

Single frame per call (real firmware repeats; one frame is enough).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 800
_TE_LONG = 1600
_TE_DELTA = 200
_PREAMBLE_PAIRS = 75
_GAP_US = 2800
_SYNC_US = 2800
_GAP_SYNC_DELTA = 800
_BIT_LEN = 64

_BUTTON_NAMES = ("Lock", "Unlock", "Trunk", "Panic")


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _rotate_left_3(b0: int, b1: int, b2: int, count: int) -> tuple[int, int, int]:
    for _ in range(count & 0xFF):
        t = b0
        b0 = ((b0 << 1) | (b1 >> 7)) & 0xFF
        b1 = ((b1 << 1) | (b2 >> 7)) & 0xFF
        b2 = ((b2 << 1) | (t >> 7)) & 0xFF
    return b0, b1, b2


def _decode_fields_exact(kb: bytes) -> tuple[int, int, int, bool]:
    b0, b1, b2, b3, b4, b5, b6, b7 = kb

    button = b0 & 0x0F
    serial = (b1 << 16) | (b2 << 8) | b3

    lo = 0
    if (b4 & 0x40) == 0:
        lo |= 0x01
    if (b4 & 0x80) == 0:
        lo |= 0x02
    if (b5 & 0x01) == 0:
        lo |= 0x04
    if (b5 & 0x02) == 0:
        lo |= 0x08
    if (b6 & 0x01) == 0:
        lo |= 0x10
    if (b6 & 0x02) == 0:
        lo |= 0x20
    if (b5 & 0x40) == 0:
        lo |= 0x40
    if (b5 & 0x80) == 0:
        lo |= 0x80

    reg_sh1 = (((b7 & 0x0F) << 4) | (b5 & 0x0C) | ((b6 >> 6) & 0x03)) & 0xFF
    reg_sh2 = (((b6 & 0x3C) << 2) | ((b7 >> 4) & 0x0F)) & 0xFF

    ser0, ser1, ser2 = _rotate_left_3(b3, b1, b2, 4 + lo)

    t1 = (ser1 ^ reg_sh1) & 0xFF
    t2 = (ser2 ^ reg_sh2) & 0xFF

    hi = ((0x04 if (t1 & 0x10) == 0 else 0) | (0x08 if (t1 & 0x20) == 0 else 0) |
          (0x02 if (t2 & 0x80) == 0 else 0) | (0x01 if (t2 & 0x40) == 0 else 0) |
          (0x40 if (t1 & 0x01) == 0 else 0) | (0x80 if (t1 & 0x02) == 0 else 0) |
          (0x20 if (t2 & 0x08) == 0 else 0) | (0x10 if (t2 & 0x04) == 0 else 0)) & 0xFF

    local34 = ser0

    x1 = (b1 ^ reg_sh1) & 0xFF
    x2 = (b2 ^ reg_sh2) & 0xFF
    reg_hi_inv = (~hi) & 0xFF
    expect1 = (((x1 ^ ((reg_hi_inv << 2) & 0xFF)) & 0x30) |
               ((x1 ^ ((reg_hi_inv >> 6) & 0xFF)) & 0x03) |
               ((x1 ^ ((~lo << 2) & 0xFF)) & 0xCC)) & 0xFF
    expect2 = (((x2 ^ ((reg_hi_inv >> 2) & 0xFF)) & 0x0C) |
               ((x2 ^ ((reg_hi_inv << 6) & 0xFF)) & 0xC0) |
               ((x2 ^ ((~lo >> 2) & 0xFF)) & 0x33)) & 0xFF

    valid = (((b1 ^ expect1) | (b2 ^ expect2)) & 0xFF) == 0 and ((b0 ^ local34) & 0xFF) == lo
    counter = ((hi << 8) | lo) & 0xFFFF
    return serial, button, counter, valid


def _encode_count(kb: bytearray, count: int) -> None:
    lo = count & 0xFF
    hi = (count >> 8) & 0xFF

    kb[4] &= 0x3F
    kb[5] &= 0x3C
    kb[6] &= 0xFC

    if (lo & 0x01) == 0:
        kb[4] |= 0x40
    if (lo & 0x02) == 0:
        kb[4] |= 0x80
    if (lo & 0x04) == 0:
        kb[5] |= 0x01
    if (lo & 0x08) == 0:
        kb[5] |= 0x02
    if (lo & 0x10) == 0:
        kb[6] |= 0x01
    if (lo & 0x20) == 0:
        kb[6] |= 0x02
    if (lo & 0x40) == 0:
        kb[5] |= 0x40
    if (lo & 0x80) == 0:
        kb[5] |= 0x80

    ser0, ser1, ser2 = _rotate_left_3(kb[3], kb[1], kb[2], 4 + lo)

    rel = (ser0 ^ kb[0]) & 0xFF
    kb[4] = (kb[4] & 0xC0) | ((rel >> 2) & 0x3F)
    kb[5] = (kb[5] & 0xCF) | ((rel << 4) & 0x30)

    t1, t2 = 0xFF, 0xFF
    if hi & 0x04:
        t1 &= 0xEF
    if hi & 0x08:
        t1 &= 0xDF
    if hi & 0x02:
        t2 &= 0x7F
    if hi & 0x01:
        t2 &= 0xBF
    if hi & 0x40:
        t1 &= 0xFE
    if hi & 0x80:
        t1 &= 0xFD
    if hi & 0x20:
        t2 &= 0xF7
    if hi & 0x10:
        t2 &= 0xFB

    new_sh1 = (t1 ^ ser1) & 0xFF
    new_sh2 = (t2 ^ ser2) & 0xFF

    kb[5] &= 0xF3
    kb[6] &= 0x3F

    kb[7] = (kb[7] & 0xF0) | ((new_sh1 >> 4) & 0x0F)

    if new_sh1 & 0x04:
        kb[5] |= 0x04
    if new_sh1 & 0x08:
        kb[5] |= 0x08
    if new_sh1 & 0x02:
        kb[6] |= 0x80
    if new_sh1 & 0x01:
        kb[6] |= 0x40

    kb[6] = (kb[6] & 0xC3) | ((new_sh2 >> 2) & 0x3C)
    kb[7] = (kb[7] & 0x0F) | ((new_sh2 << 4) & 0xF0)


class _SubaruDecoder:
    RESET, CHECK_PREAMBLE, FOUND_GAP, FOUND_SYNC, SAVE_DURATION = range(5)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET

    def _commit(self) -> None:
        data = self.decode_data & 0xFFFFFFFFFFFFFFFF
        kb = data.to_bytes(8, "big")
        serial, button, counter, valid = _decode_fields_exact(kb)
        self.result = {
            "protocol": "Subaru",
            "manufacturer": "Subaru",
            "key": data,
            "bit_len": _BIT_LEN,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": counter,
            "button": button,
            "encrypted": False,
            "crc_ok": valid,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_long(duration):
                self.decode_data = 0
                self.decode_count_bit = 0
                self.header_count = 0
                self.te_last = duration
                self.step = self.CHECK_PREAMBLE
            return

        if self.step == self.CHECK_PREAMBLE:
            if level:
                return
            if _is_long(duration) and _is_long(self.te_last):
                self.header_count += 1
                self.te_last = duration
                return
            if self.header_count >= 0x15 and abs(duration - _GAP_US) < _GAP_SYNC_DELTA:
                self.te_last = duration
                self.step = self.FOUND_GAP
            else:
                self.step = self.RESET
            return

        if self.step == self.FOUND_GAP:
            if (level and abs(duration - _SYNC_US) < _GAP_SYNC_DELTA and
                    abs(self.te_last - _GAP_US) < _GAP_SYNC_DELTA):
                self.step = self.FOUND_SYNC
            else:
                self.step = self.RESET
            return

        if self.step == self.FOUND_SYNC:
            if (not level) and (_is_long(duration) or _is_short(duration)):
                self.te_last = duration
                self.step = self.SAVE_DURATION
            else:
                self.step = self.RESET
            return

        # step == SAVE_DURATION
        next_step = self.RESET
        bit = False
        valid = False
        if level:
            if _is_long(duration):
                if _is_short(self.te_last):
                    bit, valid = False, True
            elif _is_short(duration):
                if _is_long(self.te_last):
                    bit, valid = True, True
            if valid:
                self.decode_data = (self.decode_data << 1) | (1 if bit else 0)
                self.decode_count_bit += 1
                next_step = self.FOUND_SYNC
        self.step = next_step

        if 64 <= self.decode_count_bit <= 80:
            self._commit()
            self.decode_data = 0
            self.decode_count_bit = 0
            self.step = self.RESET


def decode_subaru(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _SubaruDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def encode_with_key_subaru(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Subaru frame carrying `key` as the 24-bit serial, under
    `counter` (16-bit). Always encodes button=1 (Unlock) -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.

    decode_subaru()'s "crc_ok" is informational only, matching the real
    firmware: subaru_process_data() discards _decode_fields_exact()'s
    validity bool with `(void)` and feed() fires its callback
    unconditionally once 64 bits are collected (the Ford V0/Honda V1
    display-only-CRC pattern, not Chrysler/Mazda's gating one) -- so an
    arbitrary serial here decodes fine even though "crc_ok" usually
    comes back False (that check authenticates a genuine fob's serial
    against its own rotation-based encoding, which an arbitrary chosen
    serial has no reason to satisfy).
    """
    if bits not in (0, _BIT_LEN):
        return None

    serial = int.from_bytes(key, "big") & 0xFFFFFF
    counter &= 0xFFFF

    kb = bytearray(8)
    kb[0] = 1  # button, low nibble
    kb[1] = (serial >> 16) & 0xFF
    kb[2] = (serial >> 8) & 0xFF
    kb[3] = serial & 0xFF
    _encode_count(kb, counter)

    key64 = int.from_bytes(bytes(kb), "big")

    parts: list[int] = []
    for _ in range(_PREAMBLE_PAIRS):
        parts += [-_TE_LONG, _TE_LONG]
    parts += [-_GAP_US, _SYNC_US]

    for shift in range(63, -1, -1):
        bit = (key64 >> shift) & 1
        if bit:
            parts += [-_TE_LONG, _TE_SHORT]
        else:
            parts += [-_TE_SHORT, _TE_LONG]

    parts += [-_GAP_US, _SYNC_US]
    return " ".join(str(p) for p in parts)
