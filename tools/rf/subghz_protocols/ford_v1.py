"""Ford V1 -- cleartext-with-scrambling rolling code (issue #267,
ProtoPirate port).

Ported from ProtoPirate's protocols/ford_v1.c. Serial, button and
counter are not encrypted with a manufacturer-key cipher at all --
they live in a 9-byte "plain" block that gets reversibly bit-scrambled
("air" encoding, `_encode_inverse_block` / its inverse
`_decode_with_flag`) using a single ambiguous flag bit. No keystore
departure is needed here.

The scramble is *not* injective: for some plain9 values, both flag 0
and flag 1 re-encode to the same air9 bytes (confirmed directly by
brute-forcing both flags and re-encoding each -- a naive "re-encode
and compare" check can return the wrong one of two colliding
candidates). The real firmware resolves
this with two extra self-consistency bytes elsewhere in the 17-byte
frame (`raw[5]`, `raw[6]`) that only the correct flag's decode
reproduces; this port keeps that strict check exactly as the origin
file does, rather than trusting the ambiguous brute force. The
degraded fallback (serial read straight from raw bytes, button=0,
counter=0) fires whenever neither flag's decode satisfies the check --
a genuine real-firmware limitation for frames it cannot disambiguate,
not a porting gap. This port's own encoder sidesteps the ambiguity by
construction: `plain9[4]` (never read by any field, and never written
by `_encode_inverse_block`, so `air9[0] == plain9[0]` always) is set
equal to `plain9[0]`, and `raw[5]` is set to `plain9[3]` -- together
these make the real decoder's strict check recognize the correct flag
deterministically for every frame this encoder produces.

Bit encoding is again the "plain TE_SHORT Manchester pair per bit"
scheme, reusing kia_v5.py's verified real Manchester table. Preamble
and sync handling buffer up to 8 raw Manchester events while hunting
for the sync boundary and then replay them through the state machine
once sync is confirmed -- ported literally, including the one quirk
where the first buffered sync event, if it was a short LOW edge,
forces the Manchester machine's reset state to `Mid0` instead of the
usual `Mid1` (this is the real firmware's own polarity correction, not
a port simplification).

Same physical-merge requirement as every other module in this family
(`level_duration_make` calls are not merge-aware in the origin
encoder): adjacent same-level entries are merged globally before
decoding.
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

_TE_SHORT = 65
_TE_LONG = 130
_DELTA_LONG = 40
_DELTA_DATASYNC = 39
_SILENCE_LONG_MULT = 3

_PREAMBLE_MIN = 50
_DATA_BITS = 136
_DATA_BYTES = 17

_BUTTON_NAMES = {0: "Sync", 1: "Lock", 2: "Unlock", 4: "Trunk", 8: "Panic"}


def button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button, "??")


def _crc16(data: bytes) -> int:
    """subghz_protocol_blocks_crc16(data, len, poly=0x1021, init=0x0000):
    standard CCITT CRC16, MSB-first."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc


def _is_short(duration: int, delta: int = _DELTA_DATASYNC) -> bool:
    return abs(duration - _TE_SHORT) < delta


def _is_long(duration: int, delta: int = _DELTA_DATASYNC) -> bool:
    return abs(duration - _TE_LONG) < delta


def _decode_with_flag(raw: bytearray, flag_byte: int) -> None:
    """ford_v1_decode_with_flag, transliterated exactly. Mutates `raw`
    (9 bytes) in place."""
    if flag_byte:
        xor_byte = raw[7]
        for i in range(1, 7):
            raw[i] ^= xor_byte
    else:
        xor_byte = raw[6]
        for i in range(1, 6):
            raw[i] ^= xor_byte
        raw[7] ^= xor_byte

    b6, b7 = raw[6], raw[7]
    raw[6] = (b6 & 0xAA) | (b7 & 0x55)
    raw[7] = (b7 & 0xAA) | (b6 & 0x55)


def _encode_inverse_block(block: bytearray) -> None:
    """ford_v1_encode_inverse_block, transliterated exactly. Mutates
    `block` (9 bytes) in place -- the forward "plain9 -> air9" step."""
    total = 0
    for i in range(1, 8):
        total = (total + block[i]) & 0xFF

    p6, p7 = block[6], block[7]
    post6 = (p6 & 0xAA) | (p7 & 0x55)
    post7 = (p7 & 0xAA) | (p6 & 0x55)
    xorv = post6 ^ post7

    if bin(total).count("1") & 1:
        block[6] = xorv
        block[7] = post7
        xor_byte = post7
    else:
        block[6] = post6
        block[7] = xorv
        xor_byte = post6

    for i in range(1, 6):
        block[i] ^= xor_byte


def _encode_air_9bytes(plain9: bytes) -> bytes:
    block = bytearray(plain9)
    _encode_inverse_block(block)
    return bytes(block)


def _fields_from_plain(plain9: bytes) -> tuple[int, int, int]:
    serial = (plain9[1] << 24) | (plain9[2] << 16) | (plain9[3] << 8) | plain9[0]
    button = (plain9[5] >> 4) & 0x0F
    counter = ((plain9[5] & 0x0F) << 16) | (plain9[6] << 8) | plain9[7]
    return serial & 0xFFFFFFFF, button, counter


def _plain_apply_fields(plain9: bytearray, serial: int, button: int, counter: int) -> None:
    chk = (plain9[8] - plain9[6] - plain9[7] - plain9[5]) & 0xFF
    plain9[0] = serial & 0xFF
    plain9[1] = (serial >> 24) & 0xFF
    plain9[2] = (serial >> 16) & 0xFF
    plain9[3] = (serial >> 8) & 0xFF
    plain9[5] = ((button & 0x0F) << 4) | ((counter >> 16) & 0x0F)
    plain9[6] = (counter >> 8) & 0xFF
    plain9[7] = counter & 0xFF
    plain9[8] = (chk + plain9[7] + plain9[6] + plain9[5]) & 0xFF


def _process_frame(raw: bytearray) -> dict | None:
    calc_crc = _crc16(bytes(raw[3:15]))
    recv_crc = (raw[15] << 8) | raw[16]

    if recv_crc != calc_crc:
        raw = bytearray((~b) & 0xFF for b in raw)
        calc_crc = _crc16(bytes(raw[3:15]))
        recv_crc = (raw[15] << 8) | raw[16]

    if recv_crc != calc_crc:
        return None

    air9 = bytes(raw[6:15])

    decoded_b0 = bytearray(air9)
    _decode_with_flag(decoded_b0, 0)
    decoded_b1 = bytearray(air9)
    _decode_with_flag(decoded_b1, 1)

    if decoded_b0[3] == raw[5] and decoded_b0[4] == raw[6]:
        serial, button, counter = _fields_from_plain(bytes(decoded_b0))
        encryption_supported = True
    elif decoded_b1[3] == raw[5] and decoded_b1[4] == raw[6]:
        serial, button, counter = _fields_from_plain(bytes(decoded_b1))
        encryption_supported = True
    else:
        serial = (raw[3] << 24) | (raw[4] << 16) | (raw[5] << 8) | raw[6]
        button = 0
        counter = 0
        encryption_supported = False

    return {
        "protocol": "Ford V1",
        "manufacturer": "Ford",
        "bit_len": _DATA_BITS,
        "te": _TE_SHORT,
        "serial": serial,
        "button": button,
        "button_name": button_name(button),
        "counter": counter,
        "crc": recv_crc,
        "encryption_supported": encryption_supported,
    }


class _FordV1Decoder:
    RESET, PREAMBLE, SYNC, DATA = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.preamble_count = 0
        self.manchester_state = _MANCHESTER_RESET_STATE
        self.sync_event_idx = 0
        self.sync_event_count = 0
        self.sync_events: list[int] = [0] * 8
        self.decoded_data = 0
        self.decode_count_bit = 0
        self.raw_bytes = bytearray(_DATA_BYTES + 1)
        self.byte_count = 0
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET

    def _data_event(self, level: bool, duration: int) -> int | None:
        if _is_short(duration):
            return _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
        if _is_long(duration):
            return _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
        return None

    def _add_bit_from_event(self, event: int) -> None:
        self.manchester_state, got_bit, bit = _manchester_advance(self.manchester_state, event)
        if not got_bit:
            return
        self.decoded_data = ((self.decoded_data << 1) | (1 if bit else 0)) & 0xFF
        self.decode_count_bit += 1
        if self.decode_count_bit & 7 == 0:
            if self.byte_count < _DATA_BYTES:
                self.raw_bytes[self.byte_count] = self.decoded_data & 0xFF
                self.byte_count += 1
            self.decoded_data = 0

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if not level and _is_long(duration, _DELTA_LONG):
                self.step = self.PREAMBLE
                self.preamble_count = 1
                self.te_last = duration
            return

        if self.step == self.PREAMBLE:
            if _is_long(duration, _DELTA_LONG):
                self.preamble_count += 1
                self.te_last = duration
            elif _is_short(duration, _DELTA_DATASYNC):
                if self.preamble_count >= _PREAMBLE_MIN:
                    self.sync_event_idx = 0
                    self.sync_event_count = 1
                    self.sync_events[0] = _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
                    self.step = self.SYNC
                else:
                    self._reset()
            else:
                if self.preamble_count < _PREAMBLE_MIN:
                    self._reset()
            return

        if self.step == self.SYNC:
            is_short_edge = False
            if _is_short(duration, _DELTA_DATASYNC):
                event = _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
                is_short_edge = True
            elif _is_long(duration, _DELTA_DATASYNC):
                event = _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
            else:
                self.step = self.PREAMBLE
                return

            self.sync_event_idx += 1
            if is_short_edge:
                self.sync_event_count += 1
            if self.sync_event_idx < 8:
                self.sync_events[self.sync_event_idx] = event

            if self.sync_event_count > 2:
                self.decoded_data = 0
                self.decode_count_bit = 0
                self.byte_count = 0
                self.raw_bytes = bytearray(_DATA_BYTES + 1)
                self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)

                if self.sync_events[0] == _MANCHESTER_SHORT_LOW:
                    self.manchester_state = _MANCHESTER_MID0

                self.step = self.DATA

                for i in range(min(self.sync_event_idx, 7) + 1):
                    self._add_bit_from_event(self.sync_events[i])
                return

            if self.sync_event_idx >= 7:
                self.step = self.PREAMBLE
            return

        # step == DATA
        data_event = self._data_event(level, duration)
        if data_event is None:
            self._try_last_byte_variants()
            return

        self._add_bit_from_event(data_event)

        if self.byte_count > 16:
            self.result = _process_frame(self.raw_bytes)
            self._reset()

    def _try_last_byte_variants(self) -> None:
        """ford_v1_try_last_byte_variants, transliterated: on an
        end-of-transmission gap or odd pulse, the real frame is always
        exactly 1 bit short of a full 17th byte (a structural quirk of
        this encoding, confirmed by direct simulation against the
        verified Manchester table -- not a porting bug), so the real
        firmware brute-forces every possible completion of the last
        partial byte and keeps whichever one makes the CRC check out."""
        if self.byte_count != 16:
            self._reset()
            return

        shift = _DATA_BITS - self.decode_count_bit
        if shift <= 0 or shift > 8:
            self._reset()
            return

        variants = 1 << shift
        saved = bytes(self.raw_bytes)
        partial = self.decoded_data

        for variant in range(variants):
            self.raw_bytes = bytearray(saved)
            self.raw_bytes[16] = ((partial << shift) | variant) & 0xFF
            result = _process_frame(self.raw_bytes)
            if result is not None:
                self.result = result
                self._reset()
                return

        self._reset()


def decode_ford_v1(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _FordV1Decoder()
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


def encode_with_key_ford_v1(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Ford V1 frame carrying `key`'s leading 4 bytes as the
    32-bit serial. Always encodes button=1 (Lock) -- the
    _RollingProtocol interface has no button parameter. `te` is
    accepted for interface compatibility but unused: timings are fixed
    constants.
    """
    if bits not in (0, _DATA_BITS):
        return None
    if len(key) < 4:
        return None

    serial = int.from_bytes(key[:4], "big")
    button = 1
    counter &= 0xFFFFF

    plain9 = bytearray(9)
    _plain_apply_fields(plain9, serial, button, counter)
    # plain9[4] is never read by `_fields_from_plain`/`_plain_apply_fields`
    # and never written by `_encode_inverse_block` (block[0] is also
    # untouched by it, so air9[0] == plain9[0] always) -- but it *is*
    # read by the real decoder's two-byte self-consistency check
    # (`raw[5]`/`raw[6]` below). Setting it equal to plain9[0] is what
    # makes that check recognize the correct decode flag deterministically
    # instead of leaving it to the encode transform's own collisions
    # (the transform is not injective: two different plain9 values can
    # legitimately re-encode to the same air9 for some inputs).
    plain9[4] = plain9[0]
    air9 = _encode_air_9bytes(bytes(plain9))

    raw = bytearray(_DATA_BYTES)
    # raw[0:3] are not covered by the CRC and not read by any field
    # extraction -- free padding bytes. raw[0]'s top bit is forced to 1
    # so the very first transmitted data bit starts HIGH: the sync
    # trigger edge this port emits is a lone LOW-short pulse, and if
    # the first real data bit also started LOW, the two would merge
    # into what the real decoder's PREAMBLE state reads as just another
    # long preamble pulse (no level check there), permanently losing
    # the sync handoff and corrupting the whole frame's bit alignment.
    raw[0] = 0x80
    # raw[5] is the decoder's own self-consistency marker (matched
    # against `_decode_with_flag(air9, flag)[3]`): with plain9[4] ==
    # plain9[0] set above, the correct flag's decode always reproduces
    # plain9 exactly, so raw[5] := plain9[3] makes the strict check
    # pass deterministically.
    raw[5] = plain9[3]
    raw[6:15] = air9
    crc = _crc16(bytes(raw[3:15]))
    raw[15] = (crc >> 8) & 0xFF
    raw[16] = crc & 0xFF

    parts: list[int] = []
    for _ in range(400):
        parts += [_TE_LONG, -_TE_LONG]
    parts += [_TE_LONG, -_TE_SHORT]

    for byte in raw:
        for bit_index in range(7, -1, -1):
            bit = bool((byte >> bit_index) & 1)
            if bit:
                parts += [_TE_SHORT, -_TE_SHORT]
            else:
                parts += [-_TE_SHORT, _TE_SHORT]

    parts.append(-260)

    return " ".join(str(p) for p in _merged(parts))
