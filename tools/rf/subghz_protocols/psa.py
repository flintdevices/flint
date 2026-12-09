"""PSA (Peugeot/Citroen) -- rolling code, two cipher modes (issue #254,
ProtoPirate port).

Ported from ProtoPirate's protocols/psa.c + psa_crypto.c. A PSA remote sends
80 bits (64-bit Key1 + 16-bit Key2) Manchester-coded over one of two
physically distinct preambles that feed the *same* bit-accumulation logic:

* "Slow" framing (decoder State0->State1->State2): te_short=250us,
  te_long=500us, end-of-frame marker ~1000us (tolerance 199). State1 arms
  State2 once it has counted more than 70 (PSA_PATTERN_THRESHOLD_1=0x46)
  ~250us low preamble pulses followed by a ~500us low pulse.
* "Fast" framing (State0->State3->State4): te_short=125us, te_long=250us
  (must stay under 300us -- PSA_TE_LONG_300 -- or it's read as the
  end-of-frame marker instead), end marker ~500us (tolerance 99). State3
  arms State4 after more than 69 (PSA_PATTERN_THRESHOLD_2=0x45) ~125us low
  pulses.

Both bit-accumulators are the same Manchester FSM used by vag.py
(lib/toolbox/manchester_decoder.c) -- _M_START1/_M_MID1/_M_MID0/_M_START0,
_M_TRANSITIONS and _manchester_advance() below are that module's constants,
copied verbatim (PSA and VAG share the exact same decoder primitive in
upstream). 64 bits accumulate into Key1, then the accumulator resets and
the next 16 bits accumulate into Key2. A frame is only accepted if
`(key1_high >> 16) & 0xF == 0xA` -- a fixed, public "sync nibble". This is a
*gating* check (reject on mismatch), the same shape as Chrysler V0/Mazda
V0's CRC -- not the informational-only CRC of Ford V0/Honda V1/Subaru.

Cipher -- there is **no secret keystore anywhere for this protocol**
(confirmed: nothing under ProtoPirate's assets/ references psa). Both of
PSA's two modes are fully publicly keyed:

* Mode 0x23 ("Direct XOR") is fully invertible both directions with zero
  secret material -- same category as Chrysler V0/Mazda V0 in this
  registry. `psa_crypto_setup_byte_buffer` unpacks Key1 (byte-reversed) and
  Key2 into an 8-byte working buffer; `psa_second_stage_xor_decrypt` then
  recovers a 6-byte plaintext block (24-bit serial, 16-bit counter, CRC
  byte) via a fixed XOR network, and the low nibble of Key2's high byte is
  the button. A second, independent gate (`psa_calculate_checksum`,
  checked *in addition to* the 0xA sync-nibble gate above -- not merged
  into one check) must also pass: the nibble-sum checksum of the 6
  ciphertext bytes must agree with Key2's high nibble. `decode_psa()` fully
  recovers serial/counter/button for Mode 0x23 frames with no external key
  (`encrypted: False`).
* Mode 0x36 ("TEA") derives its *own* working key from the serial number --
  which lives inside the very ciphertext block it would decrypt. Real
  firmware punts here too (psa.c's own comment: "TEA BF deferred - use
  Brute force in receiver info" -- there is no brute-force implementation
  in this file at all). This port matches that scope exactly:
  `decode_psa()` detects a Mode 0x36 frame (via `psa_direct_xor_allowed_by_key2`,
  the *public* routing rule that decides which cipher a given Key2 implies)
  and reports it unresolved (`encrypted: True`, `serial`/`counter`/`button`:
  None) -- this is a genuine compute wall even in upstream, not a
  "secret key we don't ship" situation like star_line.py/vag.py's AUT64
  path. Mode 0x36's *encode* direction is fully determined (no secret) and
  is ported below as `_build_mode36_block` purely for cipher-primitive test
  coverage (classic TEA encrypt/decrypt are each other's inverse,
  independent of PSA's own protocol scope) -- it is **not** wired into
  `encode_with_key_psa()`, since nothing in this port can decode its own
  Mode 0x36 output (no different than real firmware's own limit).

  classic TEA (not XTEA), 32 rounds, delta=0x9E3779B9 -- but PSA's own
  `psa_crypto_tea_encrypt` has a *different* per-round key-index schedule
  than VAG's `vag_tea_encrypt`: k_idx1 = sum & 3 is computed *before*
  incrementing sum and updates v0; k_idx2 = (sum >> 11) & 3 is computed
  *after* incrementing sum (same incremented value carries into the next
  round) and updates v1. VAG's TEA instead snapshots one sum value and
  applies it to both k_idx1 and k_idx2 within the same round. Diffed
  directly against vag.py's `tea_encrypt`/`tea_decrypt` -- these are not
  interchangeable.

Encoder (PROTOPIRATE_WITH_ENCODER, psa_encoder_build_upload): unlike VAG's
encoder, PSA's writes `level_duration_make(...)` entries directly into the
upload buffer with no `pp_emit`/`pp_emit_merge` helper call anywhere in
psa.c -- so there is no merge step in the *source*, by construction. But
the raw, unmerged call sequence still contains adjacent same-level
emissions (e.g. the preamble loop's trailing low 250us pulse immediately
followed by the sync sequence's own leading low 250us pulse) that -- same
physical argument as vag.py's docstring -- can only ever appear on a wire
as one continuous pulse. This port therefore builds the full raw pulse
list first (literal transliteration of every level_duration_make call) and
merges adjacent same-level pulses as a final pass, exactly like vag.py;
the decoder needs no such step since it only ever consumes already-merged
physical edges. (Traced by hand once, to be sure: the merged 500us low
pulse right before the sync's own 500us-high marker is consumed by the
decoder's State1 as the pattern that arms State2, and the two edges after
it (the 500us-high marker, then a 250us-low edge) prime the Manchester FSM
into exactly the state Key1's top bit expects -- no inversion or off-by-one
involved, just this one merge. A second merge site bit the port during
testing: the last Key2 bit's own trailing edge can land on the same level
as the end-of-frame marker's leading edge, physically merging a 250us
pulse into the 1000us marker and pushing it outside the decoder's +-199us
end-marker tolerance for good -- upstream's own encoder has no guard
against this (it always appends the end marker unconditionally, so roughly
half of all Key2 values would hit it on real hardware too). Since the
checksum-validity search in `_build_mode23_frame` already has many
equally-valid candidate Key2s to choose from and the protocol doesn't
specify which one a real encoder should prefer, this port's search simply
prefers a candidate whose low bit avoids the merge, falling back to
upstream's literal first-found candidate only if none exists -- see the
comment at that search for the full reasoning. A third gap, also found by
testing: upstream's own "build buffer[0]/buffer[1] from scratch" path
(`preserve_ptr == NULL` -- i.e. exactly the path a fresh, non-recaptured
encode always takes) derives both bytes as plain XORs of ciphertext bytes
with no regard for the 0xA sync-nibble gate above, even though that gate
lives inside buffer[1]'s own low nibble and nothing else constrains
buffer[0]/[1] at all (not the checksum gate, not the cipher -- they exist
purely to be transmitted and checked back by the decoder). A from-scratch
upstream frame would therefore only pass its own decoder's sync-nibble
gate by a 1-in-16 coincidence. `_build_mode23_frame` forces that nibble
directly instead of leaving it to chance, keeping the same derived high
nibble.)

The encoder here only ever builds Mode 0x23 frames at the "slow" timing
(encoder.c's own `te` local is `PSA_TE_LONG_250` == 250, i.e. the *slow*
path's te_short, paired with the *slow* path's te_long=500 and end
marker=1000 -- upstream's encoder never builds a "fast"-framed upload).
`encode_with_key_psa()` picks `button` fixed to a value whose low nibble is
under 3 (Lock == 2, the same simplification every other rolling protocol
in this registry makes): `psa_direct_xor_allowed_by_key2`'s routing rule
is `(key2_high_byte & 0xF) < 3 -> always allowed`, and Key2's high byte's
low nibble is always the button nibble by construction (the checksum
search below only ever changes the *high* nibble) -- so this choice
guarantees every frame this encoder builds is always routed to, and always
decodes as, Mode 0x23. `key`'s first 3 bytes are the 24-bit serial (Mode
0x23's serial field is only 24 bits, unlike VAG's 32-bit one).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

# -- Slow framing (psa.c subghz_protocol_psa_const / State0->1->2) ----------
_SLOW_SHORT = 250
_SLOW_LONG = 500
_SLOW_END = 1000
_SLOW_END_TOL = 199
_SLOW_PATTERN_THRESHOLD = 0x46  # 70

# -- Fast framing (PSA_TE_SHORT_125/PSA_TE_LONG_250 / State0->3->4) ---------
_FAST_SHORT = 125
_FAST_LONG = 250
_FAST_LONG_CEIL = 0x12C  # 300 -- PSA_TE_LONG_300
_FAST_END = 500
_FAST_END_TOL = 99
_FAST_PATTERN_THRESHOLD = 0x45  # 69

_MAX_BITS = 0x79  # 121 -- runaway safety ceiling, not a real boundary
_KEY1_BITS = 0x40  # 64
_TOTAL_BITS = 0x50  # 80 (named PSA_KEY2_BITS upstream, but it's 64+16=80)
_BUFFER_SIZE = 48
_MASK64 = (1 << 64) - 1
_SERIAL_BYTES = 3

# -- Manchester FSM (lib/toolbox/manchester_decoder.c, transliterated; same
# -- constants as vag.py -- PSA and VAG share this exact decoder primitive) -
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


def _event(level: bool, is_long: bool) -> int:
    if is_long:
        return _M_EVENT_LONG_LOW if level else _M_EVENT_LONG_HIGH
    return _M_EVENT_SHORT_LOW if level else _M_EVENT_SHORT_HIGH


# -- Cipher: Mode 0x23 "Direct XOR" (psa.c, fully public/invertible) --------


def _setup_byte_buffer(key1_low: int, key1_high: int, key2: int) -> bytearray:
    """psa_crypto_setup_byte_buffer, transliterated: buffer[0..7] is Key1
    byte-reversed, buffer[8:9] is Key2 big-endian."""
    buffer = bytearray(_BUFFER_SIZE)
    for i in range(8):
        shift = i * 8
        if shift < 32:
            byte_val = (key1_low >> shift) & 0xFF
        else:
            byte_val = (key1_high >> (shift - 32)) & 0xFF
        buffer[7 - i] = byte_val
    buffer[9] = key2 & 0xFF
    buffer[8] = (key2 >> 8) & 0xFF
    return buffer


def _calculate_checksum(buffer: bytearray) -> None:
    checksum = 0
    for i in range(2, 8):
        checksum += (buffer[i] & 0xF) + ((buffer[i] >> 4) & 0xF)
    buffer[11] = (checksum * 0x10) & 0xFF


def _direct_xor_allowed_by_key2(key2_high_byte: int) -> bool:
    """psa_direct_xor_allowed_by_key2 -- the *public* routing rule for
    whether a frame is Mode 0x23 or must be Mode 0x36."""
    lo = key2_high_byte & 0xF
    if lo < 3:
        return True
    if lo < 7 and (key2_high_byte & 0xC) != 0:
        return True
    return False


def _direct_xor_decrypt(buffer: bytearray) -> bool:
    """psa_direct_xor_decrypt's validity gate (separate from, and in
    addition to, the 0xA sync-nibble gate checked by the decoder FSM)."""
    _calculate_checksum(buffer)
    checksum = buffer[11]
    key2_high = buffer[8]
    return (checksum ^ key2_high) & 0xF0 == 0


def _second_stage_xor_decrypt(buffer: bytearray) -> None:
    """psa_second_stage_xor_decrypt (+ psa_copy_reverse inlined):
    temp = [buf5, buf4, buf3, buf2, buf9, buf8, buf7, buf6]."""
    t0, t1, t2, t3 = buffer[5], buffer[4], buffer[3], buffer[2]
    t4, t5, t6, t7 = buffer[9], buffer[8], buffer[7], buffer[6]
    buffer[2] = t0 ^ t6
    buffer[3] = t2 ^ t0
    buffer[4] = t6 ^ t3
    buffer[5] = t7 ^ t1
    buffer[6] = t3 ^ t1
    buffer[7] = t6 ^ t4 ^ t5


def _second_stage_xor_encrypt(buffer: bytearray) -> None:
    """psa_second_stage_xor_encrypt, the inverse of the above, given
    plaintext P = buf[2:8] and caller-chosen E6=buf[8], E7=buf[9]."""
    e6, e7 = buffer[8], buffer[9]
    p0, p1, p2, p3, p4, p5 = buffer[2:8]
    e5 = p5 ^ e7 ^ e6
    e0 = p2 ^ e5
    e2 = p4 ^ e0
    e4 = p3 ^ e2
    e3 = p0 ^ e5
    e1 = p1 ^ e3
    buffer[2:8] = bytes((e0, e1, e2, e3, e4, e5))


# -- Cipher: Mode 0x36 "TEA" (public key schedule, but the working key is --
# -- derived from the serial itself -- a genuine compute wall, see the    --
# -- module docstring; encode-only, for cipher-primitive test coverage.)  --

_TEA_DELTA = 0x9E3779B9
_TEA_ROUNDS = 32
_BF1_KEY_SCHEDULE = (0x4A434915, 0xD6743C2B, 0x1F29D308, 0xE6B79A64)
_BF1_START = 0x23000000
_BF1_CONST_U4 = 0x0E0F5C41
_BF1_CONST_U5 = 0x0F5C4123


def _u32(x: int) -> int:
    return x & 0xFFFFFFFF


def psa_tea_encrypt(v0: int, v1: int, key) -> tuple[int, int]:
    """psa_crypto_tea_encrypt, transliterated exactly. NOTE this round
    structure differs from vag.py's tea_encrypt: k_idx1 = sum & 3 is taken
    *before* incrementing sum (used for v0's update), then sum increments,
    then k_idx2 = (sum >> 11) & 3 is taken from the *already-incremented*
    sum (used for v1's update) -- VAG's TEA instead reuses one sum snapshot
    for both indices within a round."""
    v0, v1 = _u32(v0), _u32(v1)
    sum_ = 0
    for _ in range(_TEA_ROUNDS):
        k_idx1 = sum_ & 3
        temp = _u32(key[k_idx1] + sum_)
        sum_ = _u32(sum_ + _TEA_DELTA)
        v0 = _u32(v0 + (temp ^ _u32(_u32((v1 >> 5) ^ _u32(v1 << 4)) + v1)))
        k_idx2 = (sum_ >> 11) & 3
        temp = _u32(key[k_idx2] + sum_)
        v1 = _u32(v1 + (temp ^ _u32(_u32((v0 >> 5) ^ _u32(v0 << 4)) + v0)))
    return v0, v1


def _tea_crc(v0: int, v1: int) -> int:
    """psa_crypto_tea_crc: simple byte-sum, folded into v1's low byte
    before the real TEA pass."""
    crc = ((v0 >> 24) & 0xFF) + ((v0 >> 16) & 0xFF) + ((v0 >> 8) & 0xFF) + (v0 & 0xFF)
    crc += ((v1 >> 24) & 0xFF) + ((v1 >> 16) & 0xFF) + ((v1 >> 8) & 0xFF)
    return crc & 0xFF


def _unpack_tea_result_to_buffer(buffer: bytearray, v0: int, v1: int) -> None:
    buffer[2] = (v0 >> 24) & 0xFF
    buffer[3] = (v0 >> 16) & 0xFF
    buffer[4] = (v0 >> 8) & 0xFF
    buffer[5] = v0 & 0xFF
    buffer[6] = (v1 >> 24) & 0xFF
    buffer[7] = (v1 >> 16) & 0xFF
    buffer[8] = (v1 >> 8) & 0xFF
    buffer[9] = v1 & 0xFF


def _build_mode36_block(serial: int, counter: int, button: int) -> tuple[int, int]:
    """psa_build_buffer_mode36, transliterated down to the (key1, key2)
    pair it produces. Encode-only (see module docstring): nothing in this
    port can decode its own output back, matching real firmware's own
    "TEA BF deferred" scope -- this exists purely so the TEA primitive
    itself has inverse test coverage."""
    v0 = ((serial & 0xFFFFFF) << 8) | ((button & 0xF) << 4) | ((counter >> 24) & 0xF)
    v1 = ((counter & 0xFFFFFF) << 8) & 0xFFFFFFFF

    crc = _tea_crc(v0, v1)
    v1 = (v1 & 0xFFFFFF00) | crc

    bf_counter = _BF1_START | (serial & 0xFFFFFF)

    wk2, wk3 = psa_tea_encrypt(_BF1_CONST_U4, bf_counter, _BF1_KEY_SCHEDULE)
    wk0, wk1 = psa_tea_encrypt(_u32((bf_counter << 8) | 0x0E), _BF1_CONST_U5, _BF1_KEY_SCHEDULE)
    working_key = (wk0, wk1, wk2, wk3)

    ev0, ev1 = psa_tea_encrypt(v0, v1, working_key)

    buffer = bytearray(_BUFFER_SIZE)
    _unpack_tea_result_to_buffer(buffer, ev0, ev1)
    buffer[0] = buffer[2] ^ buffer[6]
    buffer[1] = buffer[3] ^ buffer[7]

    key1_high = (buffer[0] << 24) | (buffer[1] << 16) | (buffer[2] << 8) | buffer[3]
    key1_low = (buffer[4] << 24) | (buffer[5] << 16) | (buffer[6] << 8) | buffer[7]
    key2 = (buffer[8] << 8) | buffer[9]
    return ((key1_high << 32) | key1_low) & _MASK64, key2


# -- Decoder (subghz_protocol_decoder_psa_feed, transliterated) ------------


class _PsaDecoder:
    def __init__(self) -> None:
        self.state = 0
        self.prev_duration = 0
        self.decode_data_low = 0
        self.decode_data_high = 0
        self.decode_count_bit = 0
        self.pattern_counter = 0
        self.manchester_state = _M_RESET_STATE
        self.key1_low = 0
        self.key1_high = 0
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        handler = (self._state0, self._state1, self._state2, self._state3, self._state4)[self.state]
        handler(level, duration)

    def _state0(self, level: bool, duration: int) -> None:
        if not level:
            return

        if duration < _SLOW_SHORT:
            tolerance = _SLOW_SHORT - duration
            if tolerance > 99:
                tolerance2 = abs(duration - _FAST_SHORT)
                if tolerance2 > 40 or duration > 180:
                    return
                new_state = 3
            else:
                new_state = 1
        else:
            tolerance = duration - _SLOW_SHORT
            if tolerance > 99:
                return
            new_state = 1

        self.decode_data_low = 0
        self.decode_data_high = 0
        self.pattern_counter = 0
        self.decode_count_bit = 0
        self.prev_duration = duration
        self.manchester_state = _M_RESET_STATE
        self.state = new_state

    def _state1(self, level: bool, duration: int) -> None:
        if level:
            return

        if duration < _SLOW_SHORT:
            tolerance = _SLOW_SHORT - duration
            if tolerance < 100:
                prev_diff = abs(self.prev_duration - _SLOW_SHORT)
                if prev_diff <= 99:
                    self.pattern_counter += 1
                self.prev_duration = duration
                return
        else:
            tolerance = duration - _SLOW_SHORT
            if tolerance < 100:
                prev_diff = abs(self.prev_duration - _SLOW_SHORT)
                if prev_diff <= 99:
                    self.pattern_counter += 1
                self.prev_duration = duration
                return
            long_diff = abs(duration - _SLOW_LONG)
            if long_diff < 100:
                if self.pattern_counter > _SLOW_PATTERN_THRESHOLD:
                    self.state = 2
                    self.decode_data_low = 0
                    self.decode_data_high = 0
                    self.decode_count_bit = 0
                    self.manchester_state = _M_RESET_STATE
                self.pattern_counter = 0
                self.prev_duration = duration
                return

        self.state = 0
        self.pattern_counter = 0
        self.prev_duration = duration

    def _state2(self, level: bool, duration: int) -> None:
        if self.decode_count_bit >= _MAX_BITS:
            self.state = 0
            self.prev_duration = duration
            return

        if level and self.decode_count_bit == _TOTAL_BITS:
            if duration >= 800:
                end_diff = abs(duration - _SLOW_END)
                if end_diff <= _SLOW_END_TOL:
                    if ((self.key1_high >> 16) & 0xF) != 0xA:
                        self.decode_data_low = 0
                        self.decode_data_high = 0
                        self.decode_count_bit = 0
                        self.state = 0
                        self.prev_duration = duration
                        return
                    self._handle_decoded_frame(direct_xor_mode=1)
                    self.state = 0
                    self.prev_duration = duration
                    return

        manchester_input = 0
        should_process = False

        if duration < _SLOW_SHORT:
            tolerance = _SLOW_SHORT - duration
            if tolerance >= 100:
                return
            manchester_input = _event(level, False)
            should_process = True
        else:
            tolerance = duration - _SLOW_SHORT
            if tolerance < 100:
                manchester_input = _event(level, False)
                should_process = True
            elif duration < _SLOW_LONG:
                diff_from_250 = duration - _SLOW_SHORT
                diff_from_500 = _SLOW_LONG - duration
                if diff_from_500 < 150 or diff_from_250 > diff_from_500:
                    manchester_input = _event(level, True)
                    should_process = True
                elif diff_from_250 < 150:
                    manchester_input = _event(level, False)
                    should_process = True
                else:
                    if duration > 10000:
                        # Upstream sets new_state=0 here but `return`s before
                        # applying it to instance->state (psa.c's own dead
                        # store) -- transliterated as-is: state stays at 2.
                        self.pattern_counter = 0
                        return
                    if 350 <= duration <= 400:
                        manchester_input = _event(level, True)
                        should_process = True
                    else:
                        return
            else:
                long_diff = duration - _SLOW_LONG
                if long_diff < 100:
                    manchester_input = _event(level, True)
                    should_process = True
                else:
                    if not level:
                        if duration > 10000:
                            self.pattern_counter = 0
                            return
                        return
                    should_process = False

        if should_process and self.decode_count_bit < _TOTAL_BITS:
            self.manchester_state, bit = _manchester_advance(self.manchester_state, manchester_input)
            if bit is not None:
                carry = (self.decode_data_low >> 31) & 1
                self.decode_data_low = ((self.decode_data_low << 1) | (1 if bit else 0)) & 0xFFFFFFFF
                self.decode_data_high = ((self.decode_data_high << 1) | carry) & 0xFFFFFFFF
                self.decode_count_bit += 1
                if self.decode_count_bit == _KEY1_BITS:
                    self.key1_low = self.decode_data_low
                    self.key1_high = self.decode_data_high
                    self.decode_data_low = 0
                    self.decode_data_high = 0

        if not level:
            return

        if not should_process:
            end_diff = abs(duration - _SLOW_END)
            if end_diff <= _SLOW_END_TOL:
                if self.decode_count_bit != _TOTAL_BITS:
                    return
                if ((self.key1_high >> 16) & 0xF) == 0xA:
                    self._handle_decoded_frame(direct_xor_mode=1)
                    self.state = 0
                    self.prev_duration = duration
                return
            return

        self.prev_duration = duration

    def _state3(self, level: bool, duration: int) -> None:
        if duration >= 250:
            if _FAST_LONG <= duration < _FAST_LONG_CEIL:
                if self.pattern_counter > _FAST_PATTERN_THRESHOLD:
                    self.state = 4
                    self.decode_data_low = 0
                    self.decode_data_high = 0
                    self.decode_count_bit = 0
                    self.manchester_state = _M_RESET_STATE
                    self.pattern_counter = 0
                    self.prev_duration = duration
                    return
            self.state = 0
            self.pattern_counter = 0
            self.prev_duration = duration
            return

        if duration < _FAST_SHORT:
            tolerance = _FAST_SHORT - duration
        else:
            tolerance = duration - _FAST_SHORT
        if tolerance < 50:
            prev_diff = abs(self.prev_duration - _FAST_SHORT)
            if prev_diff <= 49:
                self.pattern_counter += 1
            else:
                self.pattern_counter = 0
            self.prev_duration = duration
            return

        self.state = 0
        self.pattern_counter = 0
        self.prev_duration = duration

    def _state4(self, level: bool, duration: int) -> None:
        if self.decode_count_bit >= _MAX_BITS:
            self.state = 0
            self.prev_duration = duration
            return

        if not level:
            if duration < _FAST_SHORT:
                tolerance = _FAST_SHORT - duration
                if tolerance > 49:
                    return
                manchester_input = _event(level, False)
            else:
                tolerance = duration - _FAST_SHORT
                if tolerance < 50:
                    manchester_input = _event(level, False)
                elif _FAST_LONG <= duration < _FAST_LONG_CEIL:
                    manchester_input = _event(level, True)
                else:
                    return

            self.manchester_state, bit = _manchester_advance(self.manchester_state, manchester_input)
            if bit is not None:
                carry = (self.decode_data_low >> 31) & 1
                self.decode_data_low = ((self.decode_data_low << 1) | (1 if bit else 0)) & 0xFFFFFFFF
                self.decode_data_high = ((self.decode_data_high << 1) | carry) & 0xFFFFFFFF
                self.decode_count_bit += 1
                if self.decode_count_bit == _KEY1_BITS:
                    self.key1_low = self.decode_data_low
                    self.key1_high = self.decode_data_high
                    self.decode_data_low = 0
                    self.decode_data_high = 0

            self.prev_duration = duration
        else:
            end_diff = abs(duration - _FAST_END)
            if end_diff <= _FAST_END_TOL:
                if self.decode_count_bit != _TOTAL_BITS:
                    return
                if ((self.key1_high >> 16) & 0xF) != 0xA:
                    self.decode_data_low = 0
                    self.decode_data_high = 0
                    self.decode_count_bit = 0
                    self.state = 0
                    self.prev_duration = duration
                    return
                self._handle_decoded_frame(direct_xor_mode=2)
                self.state = 0
                self.prev_duration = duration
            return

    def _handle_decoded_frame(self, direct_xor_mode: int) -> None:
        key2 = self.decode_data_low & 0xFFFF
        buffer = _setup_byte_buffer(self.key1_low, self.key1_high, key2)
        key1 = ((self.key1_high << 32) | self.key1_low) & _MASK64

        result = {
            "protocol": "PSA",
            "key1": key1,
            "key2": key2,
            "bit_len": _TOTAL_BITS,
            "te": _SLOW_SHORT if direct_xor_mode == 1 else _FAST_SHORT,
            "direct_xor_mode": direct_xor_mode,
            "mode": 0x36,
            "serial": None,
            "counter": None,
            "button": None,
            "crc": None,
            "encrypted": True,
        }

        key2_high_byte = buffer[8]
        if _direct_xor_allowed_by_key2(key2_high_byte) and _direct_xor_decrypt(buffer):
            _second_stage_xor_decrypt(buffer)
            result["mode"] = 0x23
            result["button"] = buffer[8] & 0xF
            result["serial"] = (buffer[2] << 16) | (buffer[3] << 8) | buffer[4]
            result["counter"] = (buffer[5] << 8) | buffer[6]
            result["crc"] = buffer[7]
            result["encrypted"] = False

        self.decode_data_low = 0
        self.decode_data_high = 0
        self.decode_count_bit = 0
        self.result = result


def decode_psa(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _PsaDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (psa_encoder_build_upload, Mode 0x23 / slow framing only) -----

_ENCODE_BUTTON = 2  # Lock -- low nibble < 3, guarantees direct-XOR routing
_ENCODE_CRC = 0x00  # plaintext metadata byte; PSA's own CRC scheme for it
                     # isn't present in the public source -- fixed constant
                     # (buffer[1]'s sync nibble is forced directly below,
                     # independent of this value -- see _build_mode23_frame)


def _build_mode23_frame(serial: int, counter: int, crc: int, button: int) -> tuple[int, int, int]:
    """psa_build_buffer_mode23, transliterated: brute-forces buffer[9]
    (Key2 low byte) and a candidate high nibble for buffer[8] until the
    checksum gate (_direct_xor_decrypt's check) is self-consistent, exactly
    as upstream does when it has no original Key1/Key2 to preserve."""
    buffer = bytearray(_BUFFER_SIZE)
    buffer[2] = (serial >> 16) & 0xFF
    buffer[3] = (serial >> 8) & 0xFF
    buffer[4] = serial & 0xFF
    buffer[5] = (counter >> 8) & 0xFF
    buffer[6] = counter & 0xFF
    buffer[7] = crc & 0xFF
    buffer[8] = button & 0xF

    initial_plaintext = bytes(buffer[2:8])
    initial_button = buffer[8] & 0xF

    # Among the (many) buffer9_try/buffer8_high_try combinations that pass
    # the checksum gate below, upstream always keeps the first one found in
    # ascending order -- but that can pick a Key2 whose LSB is 0, which
    # makes the frame's trailing Manchester bit's own trailing edge land on
    # a *high* level immediately before the end-of-frame marker's leading
    # high edge. Those two physically merge into one pulse outside the
    # end-marker's +-199us tolerance (same "adjacent same-level pulses
    # merge" physical argument as the module docstring's encoder section),
    # so upstream's own decoder would never see a clean end marker for such
    # a frame. This is upstream's bug, not a transliteration error here
    # (hand-traced: the failure is in psa_handle_decoded_frame's
    # end-of-frame window, not in this search) -- since any checksum-valid
    # buffer9 is an equally faithful Key2 and the choice among them isn't
    # specified by the protocol, this port prefers one with Key2's LSB set
    # (avoiding the merge ambiguity) and only falls back to upstream's
    # literal first-found candidate if none exists.
    found = False
    for require_odd_buffer9 in (True, False):
        for buffer9_try in range(256):
            if require_odd_buffer9 and (buffer9_try & 1) == 0:
                continue
            for buffer8_high_try in range(16):
                buffer[2:8] = initial_plaintext
                buffer[8] = initial_button | (buffer8_high_try << 4)
                buffer[9] = buffer9_try

                _second_stage_xor_encrypt(buffer)
                _calculate_checksum(buffer)
                checksum_after = buffer[11]
                key2_high_after = checksum_after & 0xF0

                if (checksum_after ^ buffer[8]) & 0xF0 == 0:
                    buffer[8] = (buffer[8] & 0x0F) | key2_high_after
                    found = True
                    break
            if found:
                break
        if found:
            break

    if not found:
        buffer[2:8] = initial_plaintext
        buffer[8] = initial_button
        buffer[9] = 0x23
        _second_stage_xor_encrypt(buffer)
        _calculate_checksum(buffer)
        checksum_after = buffer[11]
        buffer[8] = (buffer[8] & 0x0F) | (checksum_after & 0xF0)

    buffer[0] = buffer[2] ^ buffer[6]
    # Upstream's own "no original Key1 to preserve" path (psa_encoder_build_upload,
    # preserve_ptr == NULL) derives buffer[1] the same unconstrained way --
    # but the decoder's own frame-validity gate requires buffer[1]'s low
    # nibble (it lands at bits 16-19 of key1_high) to equal 0xA. buffer[0]
    # and buffer[1] feed into nothing else (not the checksum gate, not the
    # cipher) -- they exist purely to be transmitted and checked back by
    # that gate -- so a from-scratch upstream frame would only pass it by
    # coincidence (1-in-16 odds). This port forces the required nibble
    # directly while keeping the same derived high nibble, so every frame
    # it builds is always decodable.
    buffer[1] = ((buffer[3] ^ buffer[7]) & 0xF0) | 0xA

    key1_high = (buffer[0] << 24) | (buffer[1] << 16) | (buffer[2] << 8) | buffer[3]
    key1_low = (buffer[4] << 24) | (buffer[5] << 16) | (buffer[6] << 8) | buffer[7]
    key2 = (buffer[8] << 8) | buffer[9]
    return key1_high, key1_low, key2


def _emit(raw: list[tuple[bool, int]], level: bool, duration: int) -> None:
    raw.append((level, duration))


def _merge_adjacent(raw: list[tuple[bool, int]]) -> list[tuple[bool, int]]:
    """Physical-edge merge of consecutive same-level pulses -- see the
    module docstring's encoder section for why this is required even
    though psa.c's own emission loop has no pp_emit_merge call."""
    merged: list[tuple[bool, int]] = []
    for level, duration in raw:
        if merged and merged[-1][0] == level:
            merged[-1] = (level, merged[-1][1] + duration)
        else:
            merged.append((level, duration))
    return merged


def _format_edges(edges: list[tuple[bool, int]]) -> str:
    return " ".join(str(duration if level else -duration) for level, duration in edges)


def encode_with_key_psa(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one PSA Mode 0x23 frame (slow framing). `key`'s first 3 bytes
    are the 24-bit serial -- Mode 0x23's serial field is only 24 bits wide
    (unlike e.g. VAG's 32-bit one). Always encodes button=Lock (2) -- fixed
    so the frame is always routed to, and always decodes as, Mode 0x23 (see
    module docstring). `te` is accepted for interface compatibility but
    unused: timings are fixed constants, matching upstream's own encoder.
    """
    if bits not in (0, _TOTAL_BITS):
        return None
    if len(key) < _SERIAL_BYTES:
        return None

    serial = int.from_bytes(key[:_SERIAL_BYTES], "big") & 0xFFFFFF
    counter &= 0xFFFF

    key1_high, key1_low, key2 = _build_mode23_frame(serial, counter, _ENCODE_CRC, _ENCODE_BUTTON)
    key1_data = ((key1_high << 32) | key1_low) & _MASK64

    raw: list[tuple[bool, int]] = []
    for _ in range(80):
        _emit(raw, True, _SLOW_SHORT)
        _emit(raw, False, _SLOW_SHORT)

    _emit(raw, False, _SLOW_SHORT)
    _emit(raw, True, _SLOW_LONG)
    _emit(raw, False, _SLOW_SHORT)

    for bit_i in range(63, -1, -1):
        bit_value = (key1_data >> bit_i) & 1
        if bit_value:
            _emit(raw, True, _SLOW_SHORT)
            _emit(raw, False, _SLOW_SHORT)
        else:
            _emit(raw, False, _SLOW_SHORT)
            _emit(raw, True, _SLOW_SHORT)

    for bit_i in range(15, -1, -1):
        bit_value = (key2 >> bit_i) & 1
        if bit_value:
            _emit(raw, True, _SLOW_SHORT)
            _emit(raw, False, _SLOW_SHORT)
        else:
            _emit(raw, False, _SLOW_SHORT)
            _emit(raw, True, _SLOW_SHORT)

    _emit(raw, True, _SLOW_END)
    _emit(raw, False, _SLOW_END)

    return _format_edges(_merge_adjacent(raw))
