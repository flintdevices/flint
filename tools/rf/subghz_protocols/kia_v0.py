"""Kia V0 / Suzuki V0 / Honda V0 / Mitsubishi V0 -- shared decoder, FM
registry (issue #261, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v0.c. One PWM-ish decoder FSM
(subghz_protocol_decoder_kia_feed's Reset/Preamble/SaveDuration/
CheckDuration states) feeds FOUR distinct sub-protocols that only diverge
once a candidate's bit count and CRC/key shape are known:

- **Kia** (and its twin **Mitsubishi**): 61 data bits, a trailing CRC8
  (poly 0x7F, init 0x00) over bits 8-55. The wire shape is identical for
  both -- the *only* way the real decoder tells them apart is that a
  genuine Kia fob's second repeat is preceded by a short 15-pair tail
  preamble, while a genuine Mitsubishi fob's second repeat is preceded by
  a longer 72-88 pair tail preamble (``kia_v0_decoder_finish_kia_or_honda_at_gap``'s
  ``have_last_kia``/``last_kia_data``/``preamble_pairs`` check). This is a
  real property of the two remote families, not a porting choice --
  reproduced here exactly, including that it only resolves on a frame's
  *second* repeat: like the real decoder's callback (which fires once per
  repeat and lets the last one win), ``_KiaV0Decoder`` keeps feeding the
  whole capture and returns its *last* successful commit, not its first.
- **Suzuki**: 64 bits, a different CRC8 arrangement across a "shifted"
  64-bit word, framed by its own distinctive ~2000-2500us gap (checked
  before the Kia-style 61-bit path, so it never gets misread as one).
- **Honda**: not a separate wire frame at all -- it is recovered by
  attempting ``kia_v0_honda_transform`` (reverse the bits of each of the 8
  bytes of the 61-bit Kia-shaped candidate, dropped to 60 bits first) on
  any 61-bit candidate whose *Kia* CRC fails, and accepting it as Honda
  only if the transformed 64-bit key then matches the Honda key shape
  (top nibble 0xF, next nibble 0, byte 6's low nibble 0xA). This check
  runs both inline (``kia_v0_decoder_try_honda``, as soon as the 61st bit
  lands) and at the gap (``kia_v0_decoder_finish_kia_or_honda_at_gap``, as
  a fallback) -- both call sites are reproduced.

A genuinely subtle, load-bearing but functionally harmless upstream
quirk, confirmed by direct bit-level analysis of ``kia_v0_build_kia_raw``'s
output (not guessed): the two "header" bits the decoder fabricates with
``add_bit(1); add_bit(1)`` at the Preamble->SaveDuration transition do
**not** correspond to the real wire data 1:1 -- the encoder's own ``raw``
value has its true MSB (bit 60) always clear, which the decoder's own
Preamble state silently folds into its preamble-pair count (indistinguishable
from ordinary preamble noise) rather than ever seeing it as data, and the
transition-triggering long/long pair (always bit 59, always set, part of
the ``0x0F`` marker nibble) is consumed by the transition itself and
*replaced* by the two fabricated bits rather than individually read. Net
effect: the decoded 61-bit value's own top bit ends up flipped relative to
the encoder's ``raw`` (0 -> 1) -- but every field this module reads
(serial/button/counter: bits 8-55; CRC: bits 0-7) lives entirely below
that bit, so the corruption never affects anything observable. This is
*not* a decode/encode mismatch to fix, unlike the two real encoder bugs
fixed in psa.py and fiat_v0.py this project -- it is reproduced exactly
(both sides, mechanically transliterated) because a correct transliteration
of the real decoder naturally produces it when fed the real encoder's own
output, matching real hardware behaviour.

Honda's CRC (``kia_v0_honda_crc``/``_honda_fold_counter``, a 16-entry XOR
table folding the 16-bit counter, further XORed by one of 4 header-
dependent constants) and Suzuki's "shifted key" CRC8 arrangement
(``kia_v0_suzuki_verify_shifted_crc_words``, a byte-shuffle whose exact
bit positions are transliterated verbatim, not re-derived) are both
ported unchanged, trusting the upstream arithmetic.

Timing: te_short=250us, te_long=500us, te_delta=100us (PWM: a "0" bit is
short-HIGH+short-LOW, a "1" bit is long-HIGH+long-LOW, both halves equal
duration -- not Manchester). Modulation: FM476 (2-FSK, ~4.8kBaud) per
ProtoPirate's README protocol table -- this module only ports the
decode/encode logic (per issue #261's own scope: "new module, wired into
tools/rf/protocols.py"); wiring an FM/FSK preset selector into
tools/rf/subghz.py's capture UI is not part of this issue and is not done
here -- subghz.py's rf_record()/rf_receive() calls still default to the
"ook" preset, so capturing a real Kia/Suzuki/Honda/Mitsubishi fob over the
air through the existing UI will not work until that UI wiring lands
separately. decode_kia_v0()/encode_with_key_* themselves have no
preset dependency (they operate on an already-demodulated pulse string,
however it was captured) and are fully round-trip-testable today.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 250
_TE_LONG = 500
_TE_DELTA = 100

_TYPE_KIA = 1
_TYPE_SUZUKI = 2
_TYPE_HONDA = 3
_TYPE_MITSU = 4

_BIT_COUNT_KIA = 61
_BIT_COUNT_SUZUKI = 64
_BIT_COUNT_HONDA = 72

_KIA_GAP = 1000
_KIA_GAP_BASE = 700
_KIA_GAP_SPAN = 1000
_SUZUKI_GAP = 2000
_SUZUKI_GAP_SPAN = 500

_TYPE1_SYNC = 750
_TYPE1_PREAMBLE_PAIRS = 0x13F
_TYPE2_PREAMBLE_PAIRS = 0x140
_TAIL_PREAMBLE_PAIRS = 0x0F
_MITSU_TAIL_PREAMBLE_PAIRS = 0x50
_MITSU_PREAMBLE_MIN = 72
_MITSU_PREAMBLE_MAX = 88

_MASK64 = (1 << 64) - 1

_HONDA_CRC_TABLE = (
    0x4A, 0x25, 0x96, 0x4B, 0xA1, 0xD4, 0x6A, 0x35,
    0x9E, 0x4F, 0xA3, 0xD5, 0xEE, 0x77, 0xBF, 0xDB,
)

_HONDA_BUTTON_NAMES = (
    "Unlock", "Trunk", "Lock2", "Unlock2", "Trunk2", "Unlock3", "Trunk3",
)


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _is_kia_gap(duration: int) -> bool:
    return duration >= _KIA_GAP_BASE and (duration - _KIA_GAP_BASE) <= _KIA_GAP_SPAN


def _is_suzuki_gap_strict(duration: int) -> bool:
    return duration >= _SUZUKI_GAP and (duration - _SUZUKI_GAP) <= _SUZUKI_GAP_SPAN


def _reverse_bits8(value: int) -> int:
    value = ((value >> 4) | (value << 4)) & 0xFF
    value = ((value & 0x33) << 2) | ((value >> 2) & 0x33)
    value = ((value & 0x55) << 1) | ((value >> 1) & 0x55)
    return value & 0xFF


def _crc8_poly(data: bytes, poly: int = 0x7F, init: int = 0x00) -> int:
    """subghz_protocol_blocks_crc8: generic MSB-first CRC8."""
    crc = init
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ poly) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
    return crc


def _suzuki_verify_shifted_crc_words(lo: int, hi: int) -> bool:
    r3 = (((lo >> 16) | ((hi << 16) & 0xFFFFFFFF)) & 0xFFFFFFFF) & (~0xF0000000 & 0xFFFFFFFF)
    r2 = (lo >> 12) & 0x0F
    r1 = (hi >> 12) & 0xFFFF
    r4 = (lo >> 4) & 0xFF
    r1 = ((r1 & 0xFF) << 8) | ((r1 >> 8) & 0xFF)

    buf = bytes([
        r1 & 0xFF,
        (r1 >> 8) & 0xFF,
        (r3 >> 20) & 0xFF,
        (r3 >> 12) & 0xFF,
        (r3 >> 4) & 0xFF,
        ((r3 << 4) | (r2 & 0x0F)) & 0xFF,
    ])
    return _crc8_poly(buf) == r4


def _suzuki_shifted_crc_valid(shifted_key: int) -> bool:
    lo = shifted_key & 0xFFFFFFFF
    hi = (shifted_key >> 32) & 0xFFFFFFFF
    return _suzuki_verify_shifted_crc_words(lo, hi)


def _suzuki_crc8_from_fields(serial: int, button: int, counter: int) -> int:
    cnt_u16 = counter & 0xFFFF
    c_sw = ((cnt_u16 << 8) | (cnt_u16 >> 8)) & 0xFFFF
    buf = bytes([
        c_sw & 0xFF,
        (c_sw >> 8) & 0xFF,
        (serial >> 20) & 0xFF,
        (serial >> 12) & 0xFF,
        (serial >> 4) & 0xFF,
        (button & 0xFF) | ((serial << 4) & 0xFF),
    ])
    return _crc8_poly(buf)


def _suzuki_shifted_key_from_fields(serial: int, button: int, counter: int, crc_byte: int) -> int:
    r8 = ((serial << 16) | ((crc_byte & 0xFF) << 4) | ((button & 0x0F) << 12)) & 0xFFFFFFFF
    r5 = ((((serial >> 16) & 0xFFF) | ((counter & 0xFFFF) << 12)) | 0xF0000000) & 0xFFFFFFFF
    return ((r5 << 32) | r8) & _MASK64


def _suzuki_resolve_shifted(decode_data: int) -> int | None:
    if _suzuki_shifted_crc_valid(decode_data):
        return decode_data
    from_wire = (decode_data << 1) & _MASK64
    if _suzuki_shifted_crc_valid(from_wire):
        return from_wire
    return None


def _calculate_crc_poly(data: int) -> int:
    crc_data = bytes([
        (data >> 48) & 0xFF, (data >> 40) & 0xFF, (data >> 32) & 0xFF,
        (data >> 24) & 0xFF, (data >> 16) & 0xFF, (data >> 8) & 0xFF,
    ])
    return _crc8_poly(crc_data)


def _verify_crc_poly(data: int) -> bool:
    return _calculate_crc_poly(data) == (data & 0xFF)


def _honda_transform(data: int) -> int:
    b = (data & _MASK64).to_bytes(8, "big")
    b2 = bytes(_reverse_bits8(x) for x in b)
    return int.from_bytes(b2, "big")


def _family_crc(counter: int, serial: int, button: int) -> int:
    bts = bytes([
        (counter >> 8) & 0xFF,
        counter & 0xFF,
        (serial >> 20) & 0xFF,
        (serial >> 12) & 0xFF,
        (serial >> 4) & 0xFF,
        (((serial & 0x0F) << 4) | (button & 0x0F)) & 0xFF,
    ])
    crc = 0
    for b in bts:
        crc ^= b
    return crc


def _honda_fold_counter(counter: int) -> int:
    value = 0
    for index in range(len(_HONDA_CRC_TABLE)):
        if (counter >> index) & 1:
            value ^= _HONDA_CRC_TABLE[index]
    return value & 0xFF


def _honda_crc(header: int, counter: int) -> int:
    value = _honda_fold_counter(counter)
    if header == 0xAA:
        value ^= 0xA5
    elif header == 0x2A:
        value ^= 0x21
    elif header == 0x6A:
        value ^= 0x15
    elif header == 0xFA:
        value ^= 0x73
    else:
        value ^= 0xC6
    return value & 0xFF


def _honda_header(button: int) -> int:
    button_3bit = button & 0x07
    base = 0x1A if button_3bit == 0x07 else 0x0A
    return (((button_3bit << 5) & 0xE0) | base) & 0xFF


def _build_kia_raw(serial: int, button: int, counter: int, crc: int) -> int:
    high = (0x0F000000 | ((counter & 0xFFFF) << 8) | ((serial >> 20) & 0xFF)) & 0xFFFFFFFF
    low = (((serial & 0x000FFFFF) << 12) | ((button & 0x0F) << 8) | (crc & 0xFF)) & 0xFFFFFFFF
    return ((high << 32) | low) & _MASK64


def _build_honda_key(serial: int, button: int, counter: int) -> int:
    header = _honda_header(button)
    crc = _honda_crc(header, counter)
    bts = bytes([
        0xF0,
        _reverse_bits8((counter >> 8) & 0xFF),
        _reverse_bits8(counter & 0xFF),
        (serial >> 16) & 0xFF,
        (serial >> 8) & 0xFF,
        serial & 0xFF,
        header,
        crc,
    ])
    return int.from_bytes(bts, "big")


def _honda_key_valid(key: int) -> bool:
    return (((key >> 60) & 0xF) == 0x0F and
            ((key >> 56) & 0xF) == 0x00 and
            ((key >> 8) & 0xF) == 0x0A)


def _parse_family_raw(raw: int, type_: int) -> dict:
    if type_ == _TYPE_SUZUKI:
        serial = (raw >> 16) & 0x0FFFFFFF
        button = (raw >> 12) & 0x0F
        counter = (raw >> 44) & 0xFFFF
        crc = (raw >> 4) & 0xFF
        crc_valid = _suzuki_shifted_crc_valid(raw)
    else:
        serial = (raw >> 12) & 0x0FFFFFFF
        button = (raw >> 8) & 0x0F
        counter = (raw >> 40) & 0xFFFF
        crc = raw & 0xFF
        crc_valid = _family_crc(counter, serial, button) == crc
    return {"serial": serial, "button": button, "counter": counter, "crc": crc, "crc_valid": crc_valid}


def _parse_honda_key(key: int) -> dict:
    b = (key & _MASK64).to_bytes(8, "big")
    serial = (b[3] << 16) | (b[4] << 8) | b[5]
    counter = (_reverse_bits8(b[1]) << 8) | _reverse_bits8(b[2])
    button = b[6] >> 5
    crc = b[7]
    crc_valid = _honda_crc(b[6], counter) == crc
    return {"serial": serial, "button": button, "counter": counter, "crc": crc, "crc_valid": crc_valid}


def _protocol_name(type_: int) -> str:
    return {
        _TYPE_SUZUKI: "Suzuki V0",
        _TYPE_HONDA: "Honda V0",
        _TYPE_MITSU: "Mitsubishi V0",
    }.get(type_, "Kia V0")


def _manufacturer(type_: int) -> str:
    return {
        _TYPE_SUZUKI: "Suzuki",
        _TYPE_HONDA: "Honda",
        _TYPE_MITSU: "Mitsubishi",
    }.get(type_, "Kia")


def _button_name(button: int, type_: int) -> str:
    if type_ == _TYPE_HONDA:
        if 1 <= button <= len(_HONDA_BUTTON_NAMES):
            return _HONDA_BUTTON_NAMES[button - 1]
        return "??"
    if type_ == _TYPE_SUZUKI:
        return {0x03: "Lock", 0x04: "Unlock", 0x02: "Trunk"}.get(button, "??")
    return {0x01: "Lock", 0x02: "Unlock", 0x03: "Trunk"}.get(button, "??")


class _KiaV0Decoder:
    RESET, PREAMBLE, SAVE, CHECK = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.preamble_pairs = 0
        self.have_last_kia = False
        self.last_kia_data = 0
        self.results: list[tuple[int, int, int]] = []

    def _clear(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.preamble_pairs = 0

    def _add_bit(self, bit: int) -> None:
        self.decode_data = ((self.decode_data << 1) | bit) & _MASK64
        self.decode_count_bit += 1

    def _commit(self, data: int, type_: int, bit_count: int) -> None:
        self.results.append((data, type_, bit_count))
        self._clear()

    def _try_honda(self) -> bool:
        if self.decode_count_bit != _BIT_COUNT_KIA:
            return False
        if _verify_crc_poly(self.decode_data):
            return False
        raw = self.decode_data & 0x0FFFFFFFFFFFFFFF
        key = _honda_transform(raw)
        if not _honda_key_valid(key):
            return False
        self._commit(key, _TYPE_HONDA, _BIT_COUNT_HONDA)
        return True

    def _finish_kia_or_honda_at_gap(self) -> None:
        if self.decode_count_bit != _BIT_COUNT_KIA:
            self._clear()
            return
        data = self.decode_data
        if _verify_crc_poly(data):
            type_ = _TYPE_KIA
            if (self.have_last_kia and self.last_kia_data == data and
                    _MITSU_PREAMBLE_MIN <= self.preamble_pairs <= _MITSU_PREAMBLE_MAX):
                type_ = _TYPE_MITSU
            self.last_kia_data = data
            self.have_last_kia = True
            self._commit(data, type_, _BIT_COUNT_KIA)
            return
        raw = data & 0x0FFFFFFFFFFFFFFF
        key = _honda_transform(raw)
        if _honda_key_valid(key):
            self._commit(key, _TYPE_HONDA, _BIT_COUNT_HONDA)
            return
        self._clear()

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            self._clear()
            if not level:
                return
            if not _is_short(duration):
                return
            self.step = self.PREAMBLE
            self.te_last = duration
            self.preamble_pairs = 0
            return

        if self.step == self.PREAMBLE:
            if level:
                if _is_short(duration) or _is_long(duration):
                    self.te_last = duration
                else:
                    self._clear()
                return
            if _is_short(duration) and _is_short(self.te_last):
                self.preamble_pairs += 1
                return
            if _is_long(duration) and _is_long(self.te_last):
                if self.preamble_pairs > 14:
                    self.decode_data = 0
                    self.decode_count_bit = 0
                    self._add_bit(1)
                    self._add_bit(1)
                    self.step = self.SAVE
                else:
                    self._clear()
                return
            self._clear()
            return

        if self.step == self.SAVE:
            if not level:
                self._clear()
                return
            if _is_kia_gap(duration):
                self._finish_kia_or_honda_at_gap()
                return
            if _is_suzuki_gap_strict(duration) and _is_suzuki_gap_strict(self.te_last):
                if self.decode_count_bit == _BIT_COUNT_SUZUKI:
                    shifted = _suzuki_resolve_shifted(self.decode_data)
                    if shifted is not None:
                        self._commit(shifted, _TYPE_SUZUKI, _BIT_COUNT_SUZUKI)
                    else:
                        self._clear()
                else:
                    self._clear()
                return
            if _is_short(duration) or _is_long(duration):
                self.te_last = duration
                self.step = self.CHECK
            else:
                self._clear()
            return

        # step == CHECK
        if level:
            self._clear()
            return
        if _is_short(self.te_last) and _is_short(duration):
            self._add_bit(0)
            if not self._try_honda():
                self.step = self.SAVE
            return
        if _is_long(self.te_last) and _is_long(duration):
            self._add_bit(1)
            if not self._try_honda():
                self.step = self.SAVE
            return
        if _is_suzuki_gap_strict(duration):
            self.te_last = duration
            self.step = self.SAVE
            return
        if not self._try_honda():
            self._clear()


def decode_kia_v0(data: str) -> dict | None:
    """Decode a flint signal["data"] timing string, dispatching over all
    four Kia-family sub-protocols. Keeps feeding the whole signal (not just
    until the first commit) and returns the *last* successful commit --
    matching the real decoder's repeat-overwrites-previous-display
    behaviour, which is what lets a genuine Mitsubishi fob's second repeat
    correctly upgrade the type from the first repeat's provisional "Kia".
    """
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV0Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
    if not decoder.results:
        return None

    raw_data, type_, bit_count = decoder.results[-1]
    fields = _parse_honda_key(raw_data) if type_ == _TYPE_HONDA else _parse_family_raw(raw_data, type_)
    return {
        "protocol": _protocol_name(type_),
        "manufacturer": _manufacturer(type_),
        "key": raw_data,
        "bit_len": bit_count,
        "te": _TE_SHORT,
        "serial": fields["serial"],
        "counter": fields["counter"],
        "button": fields["button"],
        "encrypted": False,
        "crc_ok": fields["crc_valid"],
    }


def _append_short_pairs(parts: list[int], count: int) -> None:
    for _ in range(count):
        parts.append(_TE_SHORT)
        parts.append(-_TE_SHORT)


def _append_data_pairs(parts: list[int], data: int, bit_count: int) -> None:
    for bit in range(bit_count - 1, -1, -1):
        duration = _TE_LONG if ((data >> bit) & 1) else _TE_SHORT
        parts.append(duration)
        parts.append(-duration)


def _build_kia_upload(raw: int) -> list[int]:
    parts: list[int] = [_TYPE1_SYNC, -_TYPE1_SYNC]
    _append_short_pairs(parts, _TYPE1_PREAMBLE_PAIRS)
    _append_data_pairs(parts, raw, _BIT_COUNT_KIA)
    parts += [1500, -1500]
    _append_short_pairs(parts, _TAIL_PREAMBLE_PAIRS)
    _append_data_pairs(parts, raw, _BIT_COUNT_KIA)
    parts.append(_KIA_GAP)
    return parts


def _build_mitsu_upload(raw: int) -> list[int]:
    parts: list[int] = [_TYPE1_SYNC, -_TYPE1_SYNC]
    _append_short_pairs(parts, _TYPE1_PREAMBLE_PAIRS)
    _append_data_pairs(parts, raw, _BIT_COUNT_KIA)
    parts += [1500, -1500]
    _append_short_pairs(parts, _MITSU_TAIL_PREAMBLE_PAIRS)
    _append_data_pairs(parts, raw, _BIT_COUNT_KIA)
    parts += [1500, -1500]
    return parts


def _build_honda_upload(transformed: int) -> list[int]:
    parts: list[int] = []
    _append_short_pairs(parts, 40)
    for _ in range(4):
        parts.append(_TE_LONG)
        parts.append(-_TE_LONG)
    _append_data_pairs(parts, transformed, 56)
    parts.append(_KIA_GAP)
    return parts


def _build_suzuki_upload(shifted: int) -> list[int]:
    """Real encoder shape (``kia_v0_build_suzuki_upload``) appends the gap
    as raw ``level_duration_make(false, GAP)`` right after the 64th bit's
    own LOW half -- two consecutive LOW entries. On real GDO0 async-serial
    hardware those physically merge into one LOW segment (setting the same
    output level twice is a no-op), which is what a real receiver -- and
    this module's own faithfully-transliterated decoder FSM -- actually
    sees. But that merged LOW no longer matches the 64th bit's own
    short/long duration against the decoder's CheckDuration step, so it
    falls through to the gap-detection branch *without* ever incrementing
    decode_count_bit to 64, and the subsequent gap-commit check (which
    requires exactly 64) never fires -- a genuine upstream encode/decode
    mismatch in the Suzuki tail, same category as the Fiat V0/PSA encoder
    bugs already found and worked around elsewhere in this registry (not
    reproduced bug-for-bug, since that would make flint's own round trip
    fail for no benefit -- a real Suzuki fob's actual transmission is
    unaffected either way, since it's real hardware, not this software
    encoder). Fix: insert one throwaway HIGH(te_short) *before* the gap's
    LOW half, so CheckDuration's short/short match already failed on
    duration alone (2000us vs ~250/500us) by the time it reaches its own
    gap fallback -- decode_count_bit stays untouched at 64, and the two
    gap halves that follow (LOW then HIGH, both naturally alternating, no
    merge) hit the real commit path exactly as intended.
    """
    parts: list[int] = []
    _append_short_pairs(parts, _TYPE2_PREAMBLE_PAIRS)
    _append_data_pairs(parts, shifted, _BIT_COUNT_SUZUKI)
    parts += [_TE_SHORT, -_SUZUKI_GAP, _SUZUKI_GAP, -_TE_SHORT]
    _append_short_pairs(parts, _TAIL_PREAMBLE_PAIRS)
    _append_data_pairs(parts, shifted, _BIT_COUNT_SUZUKI)
    return parts


def _encode(type_: int, key: bytes, counter: int, bits: int, te: int) -> str | None:
    serial = int.from_bytes(key, "big")

    if type_ == _TYPE_HONDA:
        button = 1
        raw_key = _build_honda_key(serial & 0xFFFFFF, button & 0x07, counter & 0xFFFF)
        transformed = _honda_transform(raw_key)
        parts = _build_honda_upload(transformed)
    elif type_ == _TYPE_SUZUKI:
        button = 0x04  # Unlock
        serial &= 0x0FFFFFFF
        crc = _suzuki_crc8_from_fields(serial, button & 0x0F, counter & 0xFFFF)
        shifted = _suzuki_shifted_key_from_fields(serial, button & 0x0F, counter & 0xFFFF, crc)
        # shifted's top nibble (bits 60-63) is forced to 0b1111 by the real
        # formula (kia_v0_suzuki_shifted_key_from_fields's `| 0xF0000000`),
        # but _suzuki_verify_shifted_crc_words never examines those bits
        # (hi<<16 shifts them past the 32-bit r3, and r1/r2/button/serial/
        # counter extraction all stay below bit 60 too) -- they're an
        # unchecked, decorative marker nibble. The shared decoder FSM's
        # Preamble->SaveDuration transition needs its *first* transmitted
        # bit to be 0 (silently absorbed as an ordinary preamble pair) and
        # its *second* to be 1 (the actual trigger) for the bit count to
        # come out to exactly 64 after the two bits the transition
        # fabricates replace them -- Kia's own 0x0F marker nibble happens
        # to provide this "0 then 1" prefix for free (bit 60 is always 0,
        # bit 59 is always 1), but Suzuki's all-ones nibble doesn't, so the
        # real encoder's own frame is 1 bit short of ever satisfying this
        # shared decoder's `decode_count_bit == 64` gate -- a genuine
        # upstream mismatch, same category as the Fiat V0/PSA encoder bugs
        # already documented in this registry. Since bits 60-63 are
        # unchecked, overwriting them with the needed 0b0100 prefix (bit
        # 63=0, bit 62=1, bits 61-60=0) is free: it fixes the bit count and
        # changes nothing any field extraction or CRC check reads.
        shifted = (shifted & 0x0FFFFFFFFFFFFFFF) | 0x4000000000000000
        parts = _build_suzuki_upload(shifted)
    else:
        button = 0x02  # Unlock
        serial &= 0x0FFFFFF
        partial = _build_kia_raw(serial, button & 0x0F, counter & 0xFFFF, 0)
        crc = _calculate_crc_poly(partial)
        raw = _build_kia_raw(serial, button & 0x0F, counter & 0xFFFF, crc)
        parts = _build_mitsu_upload(raw) if type_ == _TYPE_MITSU else _build_kia_upload(raw)

    return " ".join(str(p) for p in parts)


def encode_with_key_kia_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_COUNT_KIA):
        return None
    return _encode(_TYPE_KIA, key, counter, bits, te)


def encode_with_key_suzuki_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_COUNT_SUZUKI):
        return None
    return _encode(_TYPE_SUZUKI, key, counter, bits, te)


def encode_with_key_honda_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_COUNT_HONDA):
        return None
    return _encode(_TYPE_HONDA, key, counter, bits, te)


def encode_with_key_mitsubishi_v0(key: bytes, counter: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_COUNT_KIA):
        return None
    return _encode(_TYPE_MITSU, key, counter, bits, te)
