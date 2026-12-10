"""Fiat V0 -- static-emu rolling counter, no cipher at all (issue #257,
ProtoPirate port).

Ported from ProtoPirate's protocols/fiat_v0.c. Despite being flagged
``SubGhzProtocolTypeDynamic`` upstream (its ``hop`` field rolls with every
press), there is **no cryptography whatsoever** here -- ``hop`` and
``fix`` (serial) are both plain cleartext bit fields, same shape as
Chrysler V0/Mazda V0's fully-public category, just without even a
transform/XOR step. The issue's own scope note ("decode + static-emu
only") reflects this: there is nothing to decrypt, and "emulation" here
means literally replaying a captured ``fix``/``hop``/``endbyte`` triple,
not deriving a new one from a secret.

Frame: a 64-bit ``data`` word (``hop`` in the high 32 bits, ``fix`` in
the low 32), Manchester-coded MSB-first, followed by a 6-bit ``endbyte``
button code (``fiat_v0_display_suffix``: low nibble 0x4-0x7 = Lock,
0x8-0xB = Unlock, anything else "??"). 150 preamble mark/space pairs,
then an 800us low gap, then the data, repeated for up to 3 bursts
separated by a 25000us gap; the decoder returns on the first frame
that completes, same as every other module here.

**A genuine, self-inconsistent upstream bug, found and worked around
(not transliterated bug-for-bug) -- same category as the two real PSA
encoder bugs fixed in psa.py this session**: ``fiat_v0.c``'s own decoder
FSM (``subghz_protocol_decoder_fiat_v0_feed``) only ever calls
``fiat_v0_finish_packet`` once ``bit_count`` reaches 0x47 (71) -- i.e.
64 data bits + 7 more. But ``fiat_v0.c``'s own encoder
(``subghz_protocol_encoder_fiat_v0_get_upload``) only ever transmits 64
data bits + **6** endbyte bits (``for(bit = 5; bit >= 0; bit--)``) -- 70
total, not 71. Worse: this file's shared Manchester FSM (the same
state-table/transitions this registry's other Manchester modules use)
has an inherent one-bit decode latency from its ``ManchesterStateMid1``
reset state -- confirmed by direct simulation of the literal C control
flow against the literal C encoder: encoding the real 70 logical bits
produces only **69** decoded bits, two short of the 71 the decoder's own
finish condition requires. The real encoder's output can therefore
never complete through the real decoder's own FSM, for *any* input --
a genuinely broken round trip in the origin firmware itself, not a
misunderstanding on this port's part (reproduced and confirmed with a
scratch simulation before writing this module).

This port's ``decode_fiat_v0`` is a faithful, literal transliteration of
the real decoder FSM (states Reset/Preamble/Data, the exact
duration-tolerance checks, the exact ``level ? ShortLow : ShortHigh`` /
``level ? LongLow : LongHigh`` event mapping, the 64-then-7-bit
``bit_count`` thresholds) -- fixing nothing on the decode side, since a
real captured signal from an actual Fiat remote is not subject to the
encoder bug above (it's a real transmitter, not ProtoPirate's own
broken software encoder). ``encode_with_key_fiat_v0``, however,
deliberately does **not** reproduce the real encoder's 70-bit, 6-bit-tail
output verbatim (doing so would make flint's own round trip through its
own decoder fail, same unacceptable outcome the PSA fix avoided): it
sends one fixed, always-1, throwaway "warmup" bit (absorbed by the
FSM's one-bit latency with no effect on the real data -- confirmed
empirically to decode to nothing) immediately after the gap, specifically
chosen to start with a High pulse so it can never merge with the
preceding 800us Low gap, then the real 64 data bits, then a **7**-bit
endbyte tail (low 6 bits = the real 0-0x3F endbyte, top bit fixed 0, so
the decoder's own ``& 0x3F`` mask recovers it exactly) -- 72 logical
bits sent, 71 decoded, matching the real decoder's own completion
threshold exactly. Verified with a 500-case randomized round-trip sweep
before being folded into this module (see tests/test_rf_fiat_v0.py).

Like every other Manchester-framed module in this registry, adjacent
same-level half-bit pulses must be merged into one physical pulse before
emission (``_merge_adjacent``) -- the standard Manchester structural
property that a run is always exactly 1 or 2 half-periods (never more)
keeps this always classifiable as the decoder's own Short/Long buckets.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 200
_TE_LONG = 400
_TE_DELTA = 100
_GAP_US = 800
_PREAMBLE_PAIRS = 150
_TOTAL_BURSTS = 3
_INTER_BURST_GAP_US = 25000
_TRAILING_GAP_US = 5000

_DATA_BITS = 64
_TAIL_BITS = 7  # see module docstring: the real encoder sends 6, this port sends 7
_FULL_BIT_LEN = _DATA_BITS + _TAIL_BITS  # 71 == 0x47, fiat_v0.c's own finish threshold

# -- Manchester FSM (lib/toolbox/manchester_decoder.c, transliterated -------
# -- verbatim from fiat_v1.py/renault_v1.py's own copy; self-contained) -----
_M_START1, _M_MID1, _M_MID0, _M_START0 = 0, 1, 2, 3
_M_RESET_STATE = _M_MID1
_M_EVENT_SHORT_LOW, _M_EVENT_SHORT_HIGH = 0, 2
_M_EVENT_LONG_LOW, _M_EVENT_LONG_HIGH = 4, 6
_M_TRANSITIONS = (0b00000001, 0b10010001, 0b10011011, 0b11111011)


def _manchester_advance(state: int, event: int) -> tuple[int, bool | None]:
    new_state = (_M_TRANSITIONS[state] >> event) & 3
    if new_state == state:
        return _M_RESET_STATE, None
    if new_state == _M_MID0:
        return new_state, False
    if new_state == _M_MID1:
        return new_state, True
    return new_state, None


def _button_name(endbyte: int) -> str:
    """fiat_v0_display_suffix, transliterated exactly."""
    low_nibble = endbyte & 0x0F
    if 0x04 <= low_nibble <= 0x07:
        return "Lock"
    if 0x08 <= low_nibble <= 0x0B:
        return "Unlock"
    return "??"


# -- Decoder (subghz_protocol_decoder_fiat_v0_feed, transliterated exactly) -


class _Decoder:
    RESET, PREAMBLE, DATA = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0
        self.data_low = 0
        self.data_high = 0
        self.bit_count = 0
        self.manchester_state = _M_MID1
        self.hop = 0
        self.fix = 0
        self.endbyte = 0
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return

        if self.step == self.RESET:
            if not level:
                return
            if abs(duration - _TE_SHORT) < _TE_DELTA:
                self.data_low = 0
                self.data_high = 0
                self.step = self.PREAMBLE
                self.preamble_count = 0
                self.bit_count = 0
            return

        if self.step == self.PREAMBLE:
            if level:
                if abs(duration - _TE_SHORT) < _TE_DELTA:
                    self.preamble_count += 1
                else:
                    self.step = self.RESET
                return

            if abs(duration - _TE_SHORT) < _TE_DELTA:
                self.preamble_count += 1
            else:
                if self.preamble_count >= _PREAMBLE_PAIRS and abs(duration - _GAP_US) < _TE_DELTA:
                    self._enter_data()
                    return
                self.step = self.RESET
            if self.preamble_count >= _PREAMBLE_PAIRS and self.step == self.PREAMBLE:
                if abs(duration - _GAP_US) < _TE_DELTA:
                    self._enter_data()
            return

        # step == DATA
        event = None
        if abs(duration - _TE_SHORT) < _TE_DELTA:
            event = _M_EVENT_SHORT_LOW if level else _M_EVENT_SHORT_HIGH
        elif abs(duration - _TE_LONG) < _TE_DELTA:
            event = _M_EVENT_LONG_LOW if level else _M_EVENT_LONG_HIGH

        if event is not None:
            self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
            if bit is not None:
                new_bit = 1 if bit else 0
                carry = (self.data_low >> 31) & 1
                self.data_low = ((self.data_low << 1) | new_bit) & 0xFFFFFFFF
                self.data_high = ((self.data_high << 1) | carry) & 0xFFFFFFFF
                self.bit_count += 1
                if self.bit_count == _DATA_BITS:
                    self.fix = self.data_low
                    self.hop = self.data_high
                    self.data_low = 0
                    self.data_high = 0
                if self.bit_count == _FULL_BIT_LEN:
                    self.endbyte = self.data_low & 0x3F
                    self._finish()
        else:
            if self.bit_count == _FULL_BIT_LEN:
                self.endbyte = self.data_low & 0x3F
                self._finish()
            elif self.bit_count < _DATA_BITS:
                self.step = self.RESET

    def _enter_data(self) -> None:
        self.step = self.DATA
        self.preamble_count = 0
        self.data_low = 0
        self.data_high = 0
        self.bit_count = 0
        self.manchester_state = _M_MID1

    def _finish(self) -> None:
        self.result = {
            "protocol": "Fiat V0",
            "manufacturer": "Fiat",
            "serial": self.fix,
            "counter": self.hop,
            "button": self.endbyte,
            "button_name": _button_name(self.endbyte),
            "bit_len": _FULL_BIT_LEN,
            "te": _TE_SHORT,
            "encrypted": False,
        }
        self.data_low = 0
        self.data_high = 0
        self.bit_count = 0
        self.step = self.RESET


def decode_fiat_v0(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (registry-style _add_bits + the warmup-bit/7-bit-tail fix ------
# -- documented in the module docstring; NOT a literal transliteration of ---
# -- fiat_v0.c's own broken encoder -- see docstring) ------------------------


def _merge_adjacent(edges: list[tuple[bool, int]]) -> list[tuple[bool, int]]:
    merged: list[tuple[bool, int]] = []
    for level, duration in edges:
        if merged and merged[-1][0] == level:
            merged[-1] = (level, merged[-1][1] + duration)
        else:
            merged.append((level, duration))
    return merged


def _add_bits(edges: list[tuple[bool, int]], value: int, bit_count: int) -> None:
    for i in range(bit_count - 1, -1, -1):
        bit = (value >> i) & 1
        if bit:
            edges.append((True, _TE_SHORT))
            edges.append((False, _TE_SHORT))
        else:
            edges.append((False, _TE_SHORT))
            edges.append((True, _TE_SHORT))


def encode_with_key_fiat_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build a Fiat V0 TX burst (3 repeats). `key[0:4]` is the 32-bit
    `fix` (serial, big-endian, CLEARTEXT). `key[4]` (optional, default
    0x08/Unlock) is the 6-bit `endbyte` button code -- see
    `_button_name`. `counter` is the full 32-bit `hop` field (also
    CLEARTEXT -- there is no cipher in this protocol at all, see module
    docstring). `te` is accepted for interface compatibility but unused:
    timings are fixed hardware constants.
    """
    if bits not in (0, _FULL_BIT_LEN):
        return None
    if len(key) < 4:
        return None

    fix = int.from_bytes(key[0:4], "big")
    endbyte = (key[4] & 0x3F) if len(key) > 4 else 0x08
    hop = counter & 0xFFFFFFFF
    data = (hop << 32) | fix

    edges: list[tuple[bool, int]] = []
    for burst in range(_TOTAL_BURSTS):
        if burst > 0:
            edges.append((False, _INTER_BURST_GAP_US))
        for _ in range(_PREAMBLE_PAIRS):
            edges.append((True, _TE_SHORT))
            edges.append((False, _TE_SHORT))
        edges[-1] = (False, _GAP_US)
        _add_bits(edges, 1, 1)  # fixed warmup bit, see module docstring
        _add_bits(edges, data, _DATA_BITS)
        _add_bits(edges, endbyte, _TAIL_BITS)
    edges.append((False, _TRAILING_GAP_US))

    merged = _merge_adjacent(edges)
    return " ".join(str(duration if level else -duration) for level, duration in merged)
