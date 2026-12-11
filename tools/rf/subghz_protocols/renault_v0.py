"""Renault V0 (replay-class, decode + encode) rolling-code protocol
(issue #260, ProtoPirate port).

Ported from ProtoPirate's protocols/renault_v0.c. No secret key is ever
needed: ``key2`` is a *public*, 18-bit parity-matrix checksum of
``button``/``counter`` (transliterated as ``_build_key``, from
``renault_v0_build_key``) -- there is nothing to recover from a capture
(unlike Renault V1's HITAG2 cipher). This is the "replay-class" shape
the issue names, but with a real limitation: **not every (serial,
button, counter) triple is achievable** -- see
``encode_with_key_renault_v0``'s own docstring for exactly why, and the
real firmware's own encoder has the identical limitation (it aborts the
same way). In practice this means: freely replay a captured frame
as-is, or rebuild it with a new button/counter for *that same*
captured serial when the combination happens to validate -- not forge
an arbitrary new serial from nothing.

Frame: a 1000us HIGH sync pulse, 16 "1"-bit preamble pairs, then 82
data bits (`RENAULT_V0_MIN_BITS`/0x52) -- a 64-bit ``data`` word
(``serial`` in bits 63:40, ``button`` in bits 39:32, ``counter`` in
bits 31:24, 24 parity bits in bits 23:0) followed by an 18-bit
``key2`` -- both emitted MSB-first through a differential
("biphase-like") bit encoder with its own 2-state machine (distinct
from the generic Manchester FSM every other module in this registry
shares: this protocol's decode state table/event-code mapping are its
own, transliterated verbatim as ``_decoder_state_table``/
``_classify_event``). 3 repeated bursts, 25000us between them, a final
250us low tail.

A decoded frame is accepted (``renault_v0_type13_valid``, this port's
``_type13_valid``) only if: the XOR checksum of the 8 ``data`` bytes
plus 2 bytes derived from ``key2`` has its low 6 bits equal to 0x13,
``key2``'s low 2 bits equal the checksum's top 2 bits, and ``button``
is one of Trunk(0x05)/Lock(0x06)/Unlock(0x0A). Both the real encoder
and decoder are mutually consistent here (unlike fiat_v0.py's genuine
upstream encoder/decoder bit-count mismatch) -- this port transliterates
both sides literally, including the real encoder's own bit-emission
state machine (``renault_v0_emit_decoded_bit``, here ``_emit_bit``).

**Genuine upstream ambiguity, reproduced faithfully, not a porting
bug**: ``renault_v0_decode_candidate``'s own preamble-stripping
(``while(decoded_bits[preamble] == 1) preamble++``, this port's
``_decode_candidate``) counts *every* leading ``1`` bit as preamble,
with no fixed length check against the known 16-bit preamble -- if
``serial``'s own top bit is 1 (``data``'s MSB, the first real data
bit), it gets silently absorbed into the preamble count, shifting the
whole 64/18-bit extraction window by one and reliably failing
``_type13_valid``. Confirmed by direct simulation against this exact
transliteration: a serial with its top bit clear always round-trips;
one with its top bit set never does. The real firmware has this
identical limitation (same literal loop) -- this is not something this
port introduced or could fix without diverging from the source.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 0x7D  # 125
_TE_LONG = 0xFA  # 250
_TE_DELTA = 0x45  # 69
_SYNC_MIN_US = 0x320  # 800
_SYNC_HIGH_US = 1000
_MIN_BITS = 0x52  # 82
_DECODER_BIT_LIMIT = 0x6D  # 109
_DECODED_BITS_MAX = 0x70  # 112
_PREAMBLE_PAIRS = 16
_BURST_COUNT = 3
_INTER_BURST_US = 0x61A8  # 25000
_FINAL_LOW_US = 250

_BTN_TRUNK, _BTN_LOCK, _BTN_UNLOCK = 0x05, 0x06, 0x0A

# -- decode event codes (this protocol's own, NOT the shared Manchester ----
# -- constants other modules in this registry use) -------------------------
_EVENT_SHORT_HIGH, _EVENT_SHORT_LOW = 0, 2
_EVENT_LONG_HIGH, _EVENT_LONG_LOW = 4, 6
_decoder_state_table = (0x01, 0x91, 0x9B, 0xFB)

# -- public parity matrix (renault_v0_matrix, transliterated verbatim) -----
_MATRIX: tuple[tuple[int, int], ...] = (
    (0x00000001, 0x00000000), (0x04000029, 0x00000000), (0x0000001B, 0x00000000),
    (0x00000000, 0x00000000), (0x00000001, 0x00000000), (0x05220124, 0x00000000),
    (0x00000001, 0x00000000), (0x00088410, 0x00000000), (0x60132D1D, 0x00000000),
    (0x60170F87, 0x00001004), (0x00000000, 0x00000000), (0x002000A9, 0x00000000),
    (0x20863E01, 0x0000100C), (0x24BB3755, 0x00000004), (0x640199A4, 0x00000004),
    (0x24225C43, 0x00001004), (0x607886F1, 0x0000100C), (0x6007A101, 0x0000000C),
    (0x66672A10, 0x00000004), (0x4651623F, 0x00001008), (0x43380BBF, 0x00001008),
    (0x20237F84, 0x00001000), (0x4245755E, 0x00001008), (0x60AAF581, 0x00000004),
    (0x22722DAD, 0x0000000C), (0x27C617F7, 0x00000000), (0x46DE8F1B, 0x0000000C),
    (0x231DEC51, 0x00000000), (0x03ACAA0B, 0x00000008), (0x22D2BF81, 0x00000004),
    (0x626EF6AE, 0x0000100C), (0x40441F95, 0x0000000C), (0x00000001, 0x00000000),
    (0x00000000, 0x00000000), (0x20B9A590, 0x00000008), (0x656C8E86, 0x00001008),
    (0x60129F96, 0x0000000C), (0x2368F667, 0x00001000), (0x442A1A5C, 0x00000000),
    (0x04C43242, 0x0000100C), (0x22198640, 0x00001000), (0x23D6B958, 0x00001008),
)


def _button_valid(button: int) -> bool:
    return button in (_BTN_TRUNK, _BTN_LOCK, _BTN_UNLOCK)


def _button_name(button: int) -> str:
    return {_BTN_TRUNK: "Trunk", _BTN_LOCK: "Lock", _BTN_UNLOCK: "Unlock"}.get(button, "?")


def _u64_to_bytes_be(data: int) -> bytes:
    return bytes((data >> ((7 - j) * 8)) & 0xFF for j in range(8))


def _parse_fields(data: int) -> tuple[int, int, int]:
    serial = (data >> 40) & 0xFFFFFF
    button = (data >> 32) & 0xFF
    counter = (data >> 24) & 0xFF
    return serial, button, counter


def _checksum(data: int, key2: int) -> int:
    bytes_ = bytearray(_u64_to_bytes_be(data))
    bytes_.append((key2 >> 10) & 0xFF)
    bytes_.append((key2 >> 2) & 0xFF)
    checksum = 0
    for b in bytes_:
        checksum ^= b
    return checksum


def _parity32(value: int) -> int:
    value &= 0xFFFFFFFF
    value ^= value >> 16
    value ^= value >> 8
    value ^= value >> 4
    value ^= value >> 2
    value ^= value >> 1
    return value & 1


def _set_split_bit(low: int, high: int, bit: int) -> tuple[int, int]:
    if bit < 32:
        return low | (1 << bit), high
    return low, high | (1 << (bit - 32))


def _build_key(serial: int, button: int, counter: int) -> tuple[int, int]:
    """renault_v0_build_key, transliterated exactly."""
    vars_ = [1 if button == _BTN_UNLOCK else 0]
    for bit in range(6):
        vars_.append((counter >> bit) & 1)

    mask_low, mask_high = 1, 0
    mask_bit = 1
    for i in range(7):
        if vars_[i]:
            mask_low, mask_high = _set_split_bit(mask_low, mask_high, mask_bit)
        mask_bit += 1

    for i in range(6):
        for j in range(i + 1, 7):
            if vars_[i] & vars_[j]:
                mask_low, mask_high = _set_split_bit(mask_low, mask_high, mask_bit)
            mask_bit += 1

    for i in range(6):
        for j in range(i + 1, 7):
            for k in range(j + 1, 7):
                if vars_[i] & vars_[j] & vars_[k]:
                    mask_low, mask_high = _set_split_bit(mask_low, mask_high, mask_bit)
                mask_bit += 1

    parity_bits = [0] * 42
    for row in range(len(_MATRIX)):
        row_low, row_high = _MATRIX[row]
        mixed = (row_low & mask_low) ^ (row_high & mask_high)
        parity_bits[row] = _parity32(mixed)

    if counter & 0x40:
        parity_bits[41] ^= 1
    if (counter >> 7) != 0:
        parity_bits[40] ^= 1

    data_low = (counter & 0xFF) << 24
    data_high = (serial << 8) | button

    for i in range(24):
        if parity_bits[i]:
            data_low |= 1 << (23 - i)

    key2 = 0
    for i in range(24, 42):
        if parity_bits[i]:
            key2 |= 1 << (41 - i)

    data = (data_high << 32) | data_low
    return data, key2


def _type13_valid(data: int, key2: int) -> bool:
    button = (data >> 32) & 0xFF
    checksum = _checksum(data, key2)
    if (checksum & 0x3F) != 0x13:
        return False
    if (key2 & 0x03) != (checksum >> 6):
        return False
    return _button_valid(button)


def _classify_event(duration: int, level: bool) -> int | None:
    """renault_v0_classify_event, transliterated exactly."""
    if duration <= _TE_SHORT - 1:
        if (_TE_SHORT - duration) > _TE_DELTA:
            return None
        return (((1 if level else 0) ^ 1) << 1)

    if duration <= _TE_LONG - 1:
        short_delta = duration - _TE_SHORT
        long_inv_delta = _TE_LONG - duration
        if short_delta <= _TE_DELTA:
            if long_inv_delta > _TE_DELTA:
                return (((1 if level else 0) ^ 1) << 1)
            return _EVENT_LONG_HIGH if level else _EVENT_LONG_LOW
        if long_inv_delta <= _TE_DELTA:
            return _EVENT_LONG_HIGH if level else _EVENT_LONG_LOW
        return None

    if (duration - _TE_LONG) > _TE_DELTA:
        return None
    return _EVENT_LONG_HIGH if level else _EVENT_LONG_LOW


def _advance(state: int, event_code: int) -> tuple[int, bool | None]:
    next_state = (_decoder_state_table[state] >> event_code) & 0x03
    if next_state == state:
        return state, None
    if next_state == 1:
        return next_state, True
    if next_state == 2:
        return next_state, False
    return next_state, None


# -- Decoder (subghz_protocol_decoder_renault_v0_feed, transliterated exactly)


class _Decoder:
    RESET, DATA = 0, 1

    def __init__(self) -> None:
        self.step = self.RESET
        self.manchester_state = 1
        self.decoded_bits: list[int] = []
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return

        if self.step == self.RESET:
            if level and duration >= _SYNC_MIN_US:
                self.step = self.DATA
                self.decoded_bits = []
                self.manchester_state = 1
            return

        if len(self.decoded_bits) > _DECODER_BIT_LIMIT:
            self._decode_candidate()
            self.step = self.RESET
            return

        event_code = _classify_event(duration, level)
        if event_code is None:
            self._decode_candidate()
            if level and duration >= _SYNC_MIN_US:
                self.step = self.DATA
                self.decoded_bits = []
                self.manchester_state = 1
            else:
                self.step = self.RESET
            return

        state = self.manchester_state & 0x03
        next_state, bit = _advance(state, event_code)
        if next_state == state:
            return
        self.manchester_state = next_state
        if bit is not None:
            self.decoded_bits.append(1 if bit else 0)

    def _decode_candidate(self) -> None:
        bit_count = len(self.decoded_bits)
        if bit_count <= 0x51:
            return

        preamble = 0
        while preamble < bit_count and self.decoded_bits[preamble] == 1:
            preamble += 1
        if preamble <= 9:
            return
        if (bit_count - preamble) <= 0x51:
            return

        data = 0
        for i in range(64):
            data = (data << 1) | (self.decoded_bits[preamble + i] & 1)

        key2 = 0
        for i in range(18):
            key2 = (key2 << 1) | (self.decoded_bits[preamble + 64 + i] & 1)

        if not _type13_valid(data, key2):
            return

        serial, button, counter = _parse_fields(data)
        self.result = {
            "protocol": "Renault V0",
            "manufacturer": "Renault",
            "serial": serial,
            "counter": counter,
            "button": button,
            "button_name": _button_name(button),
            "key2": key2,
            "bit_len": _MIN_BITS,
            "te": _TE_SHORT,
            "encrypted": False,
        }


def decode_renault_v0(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (renault_v0_build_upload/_emit_decoded_bit, transliterated -----
# -- exactly) ----------------------------------------------------------------


def _merge_adjacent(edges: list[tuple[bool, int]]) -> list[tuple[bool, int]]:
    merged: list[tuple[bool, int]] = []
    for level, duration in edges:
        if merged and merged[-1][0] == level:
            merged[-1] = (level, merged[-1][1] + duration)
        else:
            merged.append((level, duration))
    return merged


def _emit_bit(edges: list[tuple[bool, int]], state: int, bit: bool) -> int:
    """renault_v0_emit_decoded_bit, transliterated exactly. Returns the
    (possibly updated) state."""
    if state == 1:
        if bit:
            edges.append((False, _TE_SHORT))
            edges.append((True, _TE_SHORT))
            return state
        edges.append((False, _TE_LONG))
        return 2

    if bit:
        edges.append((True, _TE_LONG))
        return 1

    edges.append((True, _TE_SHORT))
    edges.append((False, _TE_SHORT))
    return state


def _get_bit_msb82(data: int, key2: int, bit_index: int) -> bool:
    if bit_index <= 0x3F:
        return ((data >> (63 - bit_index)) & 1) != 0
    return ((key2 >> (0x51 - bit_index)) & 1) != 0


def encode_with_key_renault_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build a Renault V0 TX burst (3 repeats). `key[0:3]` is the 24-bit
    `serial`, big-endian. `key[3]` is `button` (Trunk=0x05/Lock=0x06/
    Unlock=0x0A -- `_button_valid`; any other value is rejected, since the
    real decoder's own accept gate requires it). `counter` is the 8-bit
    rolling counter (masked to 0xFF). There is no secret key anywhere in
    this protocol -- `key2` is a public parity checksum this function
    computes itself (`_build_key`), same as the real firmware does; see
    the module docstring.

    **Not every serial/button/counter triple is achievable.** The 24
    parity bits only encode 7 bits' worth of (button, counter)
    information (`_build_key`'s `vars_`/mask construction never touches
    `serial` at all), while the accept checksum XORs in the *entire*
    `data` word, serial included -- so whether a given combination
    satisfies `_type13_valid` depends on `serial`'s own byte-XOR landing
    on the one value the rest of the frame needs. (This port verified
    the exact relationship: for a fixed button/counter, there are
    exactly 1-in-256 valid 24-bit serials by their `byte0^byte1^byte2`.)
    The real firmware's own encoder has exactly this same limitation --
    `subghz_protocol_encoder_renault_v0_deserialize` rebuilds via the
    identical `renault_v0_build_key` and aborts
    (`SubGhzProtocolStatusError`) if the rebuilt frame doesn't pass
    `renault_v0_type13_valid` -- so this function does the same: `None`
    on an unachievable combination, rather than a signal flint's own
    decoder would reject anyway. `te` is accepted for interface
    compatibility but unused: timings are fixed hardware constants.
    """
    if bits not in (0, _MIN_BITS):
        return None
    if len(key) < 4:
        return None

    serial = int.from_bytes(key[0:3], "big")
    button = key[3]
    if not _button_valid(button):
        return None
    counter &= 0xFF

    data, key2 = _build_key(serial, button, counter)
    if not _type13_valid(data, key2):
        return None

    edges: list[tuple[bool, int]] = []
    for burst in range(_BURST_COUNT):
        edges.append((True, _SYNC_HIGH_US))

        state = 1
        for _ in range(_PREAMBLE_PAIRS):
            state = _emit_bit(edges, state, True)

        for bit_index in range(_MIN_BITS):
            bit = _get_bit_msb82(data, key2, bit_index)
            state = _emit_bit(edges, state, bit)

        if state == 2:
            edges.append((True, _TE_SHORT))

        trailing_low = _INTER_BURST_US if burst + 1 < _BURST_COUNT else _FINAL_LOW_US
        edges.append((False, trailing_low))

    merged = _merge_adjacent(edges)
    return " ".join(str(duration if level else -duration) for level, duration in merged)
