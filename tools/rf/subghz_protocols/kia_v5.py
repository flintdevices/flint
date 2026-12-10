"""Kia V5 — custom-cipher rolling code (issue #264, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v5.c. Like star_line.py and
kia_v3_v4.py, the counter is recoverable only via a "mixer" cipher
keyed by a per-manufacturer 64-bit secret (`get_kia_v5_key()`, the
origin project's own fourth Kia keystore entry) that flint ships no
keystore database for -- same documented departure as those two
modules: decode_kia_v5() always reports the cleartext serial/button
(pure bit extraction, no key needed) with `"encrypted": True,
"counter": None, "hop": <undecrypted 32-bit mixer input>`, and a caller
who *does* have the manufacturer key can run `mixer_decode()` on `hop`
separately (how the tests below validate the encoder's `mixer_encode`
round trip).

Unlike kia_v3_v4.c, this mixer is not KeeLoq -- it's a bespoke 18-round,
8-step-per-round bit-shuffling cipher with no public name, transliterated
exactly (`mixer_decode`/`mixer_encode`, both bit-for-bit ports of the
origin's 8-bit state registers s0..s3 / state_a..state_d).

Bit encoding (`kia_v5_emit_manchester_bit`) is the same "plain TE_SHORT
Manchester pair per bit" scheme as kia_v2.c's data section (bit=1 ->
(LOW, HIGH); bit=0 -> (HIGH, LOW), both TE_SHORT). Unlike kia_v2.py, this
port uses the real `lib/toolbox/manchester_decoder.c` state table
directly (transliterated below as `_manchester_advance`) rather than the
half-period-pairing shortcut: a local checkout of Momentum-Firmware gave
ground truth for the table and its reset/output rule (the uncertainty
that made kia_v2.py abandon the table was about an untrusted web-fetched
transcription, not the table itself). This matters here specifically
because kia_v5's preamble-to-data handoff leaves two leftover sync edges
(indices 402/403 of the encoder's `upload`) that get fed into the
Manchester machine *before* the real 64 data bits -- the machine's
`ManchesterStateMid1` reset state (set once, on the RESET->CHECK_PREAMBLE
transition, and left untouched for the rest of the preamble) absorbs
those two edges as one half-bit boundary with no bit emitted, exactly
matching the real firmware; half-period pairing alone does not reproduce
that absorption correctly.

The real decoder never gates on a CRC or a mixer/key match at all (unlike
kia_v3_v4.c): it commits unconditionally once at least 64 bits have been
collected, regardless of whether a manufacturer key was ever loaded (it
falls back to an all-zero key if none is -- i.e. real firmware without a
keystore *also* can't show a meaningful counter, it just doesn't say so
explicitly). That unconditional commit only fires on a genuinely invalid
(neither TE_SHORT nor TE_LONG) pulse duration, which never occurs
mid-transmission for this bit encoding (every repeat's own preamble/sync/
data bits are all plain short/long durations) -- so, same as every other
"two bursts" protocol in this registry, a real multi-repeat capture only
ever finishes decoding its first repeat once the whole transmission ends
and genuine RF silence follows, which this port's encoder reproduces with
a single trailing large-duration gap value rather than a second repeat.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 400
_TE_LONG = 800
_TE_DELTA = 150
_PREAMBLE_PAIRS = 200
_DATA_BITS = 64
_MIN_BIT_COUNT = 64
_MANUFACTURER_KEY_BYTES = 8
_TRAILING_GAP = 5000


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _reverse_bits8(value: int) -> int:
    r = 0
    for i in range(8):
        r = (r << 1) | ((value >> i) & 1)
    return r


def _yek_transform(x: int) -> int:
    """Byte-position-swap + per-byte-bit-reversal; self-inverse, used both
    data->yek (decode) and yek->data (encode)."""
    out = 0
    for i in range(8):
        byte = (x >> (i * 8)) & 0xFF
        out |= _reverse_bits8(byte) << ((7 - i) * 8)
    return out


def _build_keystore(mf_key: int) -> list[int]:
    return [(mf_key >> ((7 - i) * 8)) & 0xFF for i in range(8)]


def mixer_decode(encrypted: int, mf_key: int) -> int:
    """kia_v5.c's `mixer_decode`, transliterated exactly."""
    s0 = encrypted & 0xFF
    s1 = (encrypted >> 8) & 0xFF
    s2 = (encrypted >> 16) & 0xFF
    s3 = (encrypted >> 24) & 0xFF

    keystore = _build_keystore(mf_key)
    round_index = 1
    for _ in range(18):
        r = keystore[round_index] & 0xFF
        for _step in range(8):
            if (s3 & 0x40) == 0:
                base = 0x74 if (s3 & 0x02) == 0 else 0x2E
            else:
                base = 0x3A if (s3 & 0x02) == 0 else 0x5C

            if s2 & 0x08:
                base = (((base >> 4) & 0x0F) | ((base & 0x0F) << 4)) & 0xFF
            if s1 & 0x01:
                base = ((base & 0x3F) << 2) & 0xFF
            if s0 & 0x01:
                base = (base << 1) & 0xFF

            temp = (s3 ^ s1) & 0xFF
            s3 = ((s3 & 0x7F) << 1) & 0xFF
            if s2 & 0x80:
                s3 |= 0x01
            s2 = ((s2 & 0x7F) << 1) & 0xFF
            if s1 & 0x80:
                s2 |= 0x01
            s1 = ((s1 & 0x7F) << 1) & 0xFF
            if s0 & 0x80:
                s1 |= 0x01
            s0 = ((s0 & 0x7F) << 1) & 0xFF

            chk = (base ^ (r ^ temp)) & 0xFF
            if chk & 0x80:
                s0 |= 0x01
            r = ((r & 0x7F) << 1) & 0xFF
        round_index = (round_index - 1) & 0x7
    return (s0 + (s1 << 8)) & 0xFFFF


def mixer_encode(serial: int, counter: int, button: int, mf_key: int) -> int:
    """kia_v5.c's `mixer_encode`, transliterated exactly."""
    keystore = _build_keystore(mf_key)

    state_a = ((serial >> 8) & 0x0F) | ((button & 0x0F) << 4)
    state_b = (counter >> 8) & 0xFF
    state_c = serial & 0xFF
    state_d = counter & 0xFF

    ks_idx = 0
    for _round_i in range(18):
        r = keystore[ks_idx] & 0xFF
        ks_idx = (ks_idx + 1) & 0x07

        running_d = state_d
        for _step in range(8):
            if (state_a & 0x80) == 0:
                base = 0x74 if (state_a & 0x04) == 0 else 0x2E
            else:
                base = 0x3A if (state_a & 0x04) == 0 else 0x5C

            if state_c & 0x10:
                base = (((base >> 4) & 0x0F) | ((base & 0x0F) << 4)) & 0xFF
            if state_b & 0x02:
                base = ((base & 0x3F) << 2) & 0xFF

            base_final = base
            if running_d & 0x02:
                base_final = ((base & 0x7F) << 1) & 0xFF

            carry_b = (state_b & 0x01) != 0
            carry_c = (state_c & 0x01) != 0
            carry_a = (state_a & 0x01) != 0

            new_d = running_d >> 1
            if carry_b:
                new_d |= 0x80

            running_d ^= state_c

            state_b = state_b >> 1
            if carry_c:
                state_b |= 0x80

            state_c = state_c >> 1
            if carry_a:
                state_c |= 0x80

            feedback = (((running_d ^ r) << 7) ^ base_final) & 0xFF
            state_a = state_a >> 1
            if feedback & 0x80:
                state_a |= 0x80

            r = r >> 1
            running_d = new_d
        state_d = running_d

    return ((state_a << 24) | (state_c << 16) | (state_b << 8) | state_d) & 0xFFFFFFFF


_MANCHESTER_START1, _MANCHESTER_MID1, _MANCHESTER_MID0, _MANCHESTER_START0 = range(4)
_MANCHESTER_TRANSITIONS = (0b00000001, 0b10010001, 0b10011011, 0b11111011)
_MANCHESTER_SHORT_LOW, _MANCHESTER_SHORT_HIGH = 0, 2
_MANCHESTER_LONG_LOW, _MANCHESTER_LONG_HIGH = 4, 6
_MANCHESTER_RESET_STATE = _MANCHESTER_MID1


def _manchester_advance(state: int, event: int | None) -> tuple[int, bool, bool | None]:
    """`lib/toolbox/manchester_decoder.c`'s `manchester_advance`, transliterated
    exactly from a local Momentum-Firmware checkout (ground truth, not a
    web-fetched transcription -- see module docstring)."""
    if event is None:
        return _MANCHESTER_RESET_STATE, False, None

    new_state = (_MANCHESTER_TRANSITIONS[state] >> event) & 0x3
    if new_state == state:
        return _MANCHESTER_RESET_STATE, False, None

    if new_state == _MANCHESTER_MID0:
        return new_state, True, False
    if new_state == _MANCHESTER_MID1:
        return new_state, True, True
    return new_state, False, None


def _calculate_crc(data: int) -> int:
    crc = 0
    for i in range(63, -1, -1):
        bit = (data >> i) & 1
        shifted_out = (crc >> 1) & 1
        crc = ((crc & 1) << 1) | bit
        if shifted_out:
            crc ^= 3
    return crc & 3


class _KiaV5Decoder:
    RESET, CHECK_PREAMBLE, DATA = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.bit_count = 0
        self.decoded_data = 0
        self.saved_key = 0
        self.manchester_state = _MANCHESTER_RESET_STATE
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.bit_count = 0
        self.decoded_data = 0
        self.saved_key = 0

    def _commit(self) -> None:
        if self.bit_count < _MIN_BIT_COUNT:
            return

        crc = self.decoded_data & 0x07
        yek = _yek_transform(self.saved_key)
        serial = (yek >> 32) & 0x0FFFFFFF
        button = (yek >> 60) & 0x0F
        encrypted = yek & 0xFFFFFFFF

        self.result = {
            "protocol": "Kia V5",
            "manufacturer": "Kia",
            "key": self.saved_key,
            "bit_len": min(self.bit_count, 67),
            "te": _TE_SHORT,
            "serial": serial,
            "counter": None,
            "button": button,
            "encrypted": True,
            "hop": encrypted,
            "crc": crc,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_short(duration):
                self.step = self.CHECK_PREAMBLE
                self.te_last = duration
                self.header_count = 1
                self.bit_count = 0
                self.decoded_data = 0
                self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)
            return

        if self.step == self.CHECK_PREAMBLE:
            if level:
                if _is_long(duration):
                    if self.header_count > 40:
                        self.step = self.DATA
                        self.bit_count = 0
                        self.decoded_data = 0
                        self.saved_key = 0
                        self.header_count = 0
                    else:
                        self.te_last = duration
                elif _is_short(duration):
                    self.te_last = duration
                else:
                    self.step = self.RESET
            else:
                if _is_short(duration) and _is_short(self.te_last):
                    self.header_count += 1
                elif _is_long(duration) and _is_short(self.te_last):
                    self.header_count += 1
                elif _is_long(self.te_last):
                    self.header_count += 1
                else:
                    self.step = self.RESET
                self.te_last = duration
            return

        # step == DATA
        if _is_short(duration):
            event = _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
        elif _is_long(duration):
            event = _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
        else:
            if self.bit_count >= _MIN_BIT_COUNT:
                self._commit()
            self._reset()
            return

        if self.bit_count <= 66:
            self.manchester_state, got_bit, bit = _manchester_advance(
                self.manchester_state, event
            )
            if got_bit:
                self.decoded_data = (self.decoded_data << 1) | (1 if bit else 0)
                self.bit_count += 1
                if self.bit_count == _DATA_BITS:
                    self.saved_key = self.decoded_data
                    self.decoded_data = 0

        self.te_last = duration


def decode_kia_v5(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV5Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def _emit_manchester_bit(parts: list[int], bit: bool) -> None:
    if bit:
        parts.extend([-_TE_SHORT, _TE_SHORT])
    else:
        parts.extend([_TE_SHORT, -_TE_SHORT])


def _merged(parts: list[int]) -> list[int]:
    """Collapse adjacent same-sign entries (encoder emits via plain `pp_emit`,
    never `pp_emit_merge`, so consecutive same-level edges can appear back to
    back -- physically impossible on real RF; a real receiver reports one
    merged pulse. Safe to merge globally here: the only two adjacent same-sign
    boundaries this encoder can produce are the preamble/sync boundary (both
    on the LOW side, which only feeds header-count accumulation) and
    bit-to-bit boundaries within the data/CRC/end-marker run (which the real
    Manchester table's Long* events are explicitly designed to absorb)."""
    out: list[int] = []
    for value in parts:
        if out and (out[-1] > 0) == (value > 0):
            out[-1] += value
        else:
            out.append(value)
    return out


def encode_with_key_kia_v5(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Kia V5 frame carrying `key`'s leading bytes as the 28-bit
    serial and its last 8 bytes as the fob's 64-bit manufacturer key (the
    real secret -- see module docstring). Always encodes button=1 -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _MIN_BIT_COUNT):
        return None
    if len(key) <= _MANUFACTURER_KEY_BYTES:
        return None

    manufacturer_key = int.from_bytes(key[-_MANUFACTURER_KEY_BYTES:], "big")
    serial = int.from_bytes(key[:-_MANUFACTURER_KEY_BYTES], "big") & 0x0FFFFFFF
    button = 1
    counter &= 0xFFFF

    mixer = mixer_encode(serial, counter, button, manufacturer_key)
    yek = ((button & 0x0F) << 60) | (serial << 32) | mixer
    replay_data = _yek_transform(yek)
    crc = _calculate_crc(replay_data)

    parts: list[int] = []
    for _ in range(_PREAMBLE_PAIRS):
        parts += [_TE_SHORT, -_TE_SHORT]

    parts += [-_TE_SHORT, _TE_LONG, -_TE_SHORT, _TE_SHORT]

    for b in range(_DATA_BITS - 1, -1, -1):
        _emit_manchester_bit(parts, bool((replay_data >> b) & 1))

    _emit_manchester_bit(parts, False)
    _emit_manchester_bit(parts, bool((crc >> 1) & 1))
    _emit_manchester_bit(parts, bool(crc & 1))

    parts += [-_TE_SHORT, _TE_SHORT]

    # The end-of-frame "invalid duration" trailing gap: real multi-repeat
    # transmissions never hit this mid-stream (every repeat's own bits
    # are plain short/long durations -- see module docstring), so a
    # single-frame round trip needs an explicit silence marker here for
    # CollectRawBits-equivalent `_KiaV5Decoder` to ever commit.
    parts.append(-_TRAILING_GAP)

    return " ".join(str(p) for p in _merged(parts))
