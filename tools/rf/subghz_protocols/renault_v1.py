"""Renault V1 (HITAG2) -- rolling code, real bounded brute-force recovery
(issue #256, ProtoPirate port).

Ported from ProtoPirate's protocols/renault_v1.c. Shape-wise this sits
between Fiat V1 and StarLine/VAG: like Fiat V1, serial/button/counter10
are **cleartext on the wire** -- but unlike Fiat V1 (9 public known keys)
there is **no known-keys table at all** for Renault V1 (confirmed: no
``renault_v1_known_keys[]`` anywhere in the source, and nothing under
ProtoPirate's ``assets/`` references "renault"). The secret is purely an
IV/seed baked into the cipher's *clocking*, not a withheld key file
(StarLine/VAG's shape) and not a public key table (Fiat V1's shape) --
it is recovered by a real, bounded brute-force over 2**18 (``0x40000``)
candidate IVs, exactly as ``hitag2_brute_force_run`` does in firmware.
``decode_renault_v1()`` therefore always actually *runs* that brute force
(unlike PSA's Mode 0x36, which reports "nobody has this" and gives up) --
this can take a real, non-trivial amount of wall-clock time in pure Python
for a frame whose IV is nowhere near brute-forceable in the worst case (a
genuine capture with an unknown IV scans the full 262144 candidates before
reporting a miss), but production code gets a real time budget; test
cases are kept fast by crafting an IV whose brute-forceable residual bits
are 0 or small, so the search exits on (or near) its first iteration --
see tests/test_rf_renault_v1.py.

Two unrelated HITAG2-like ciphers exist in renault_v1.c -- this port
implements only the one that matters:

* ``hitag2_authenticator`` (~line 219): a *different*, textbook/public-
  Proxmark-style 48-bit-state HITAG2 cipher (``hitag2_f20`` filter +
  classic Galois LFSR feedback), used upstream ONLY as a plausibility
  check for a caller-*supplied* key against an already-decrypted hop
  (``hitag2_key_matches_hop``). Renault V1 ships no keys to plug into it
  (see above), so it has zero use in this port and is intentionally
  **not transliterated** -- porting it would add a non-trivial,
  easy-to-get-wrong 48-bit bit-injection-order function with no caller in
  flint, the same call StarLine's docstring makes for the (unported)
  keystore-lookup path.
* ``hitag2_filter``/``hitag2_feedback``/``hitag2_shift_state``/
  ``hitag2_shift_u32``/``hitag2_clock_cipher`` (~line 434): the REAL wire
  cipher, used by both the encoder and the brute-forcer. Same filter
  tables (0x2C79, 0x6671, 0x7907287B) and feedback masks (0xB3, 0x80,
  0x83, 0x22, 0x00, 0x73) as Fiat V1's cipher (fiat_v1.py's
  ``_hitag2_filter``/``_hitag2_feedback``) -- re-ported here independently
  (this registry's modules carry zero cross-imports, see e.g. vag.py's
  own copy of the Manchester FSM) because the *state init* is completely
  different: ``state[0:4]`` = the 4 serial bytes (big-endian, CLEARTEXT,
  no key material at all), ``state[4:6]`` = ``hitag2_serial_permute(serial)
  [4:6]`` -- a fixed, public, serial-only bit-scramble, transliterated
  byte-by-byte from source (every C ``~x`` masked with ``& 0xFF``/a small
  mask at the point of use, since Python ints never wrap -- this function
  is dense and was *not* algebraically simplified, per the port brief).

Frame (11 raw bytes = 104 bits on air, MSB-first, 16-bit header + 64-bit
"key" + 24-bit "key_2"):
  raw[0..3] = serial, 32-bit big-endian                 CLEARTEXT
  raw[4]    = btn (high nibble) | cnt10[9:6] (low nibble)
  raw[5]    = cnt10[5:0] (top 6 bits) | hop[31:30] (low 2 bits)
  raw[6]    = hop[29:22]
  raw[7]    = hop[21:14]
  raw[8]    = hop[13:6]
  raw[9]    = hop[5:0] (top 6 bits) | tail (low 2 bits)
  raw[10]   = plain XOR checksum of raw[0..9] (``hitag2_frame_xor``)

Unlike Fiat V1 (whose equivalent authenticator check is informational
only), the header value (must be exactly 1 after un-inversion) and this
checksum are **hard gates** here -- ``hitag2_accept_frame`` rejects on
either failure, the same category as Chrysler V0/Mazda V0/PSA's gating
CRC. There is **no button-validity gate**: ``hitag2_accept_frame`` checks
only header + checksum, so any 4-bit button nibble decodes fine (reported
via ``_button_name()``, "??" for anything not in
``hitag2_get_button_name``'s table of {0,1,2,4,8}).

Wire bit-inversion trap -- and why the encoder does NOT need to invert
anything itself: the *decoder* un-inverts every one of the three fields
(``header = ~decode_data``, ``data = ~decode_data``,
``key_2 = (~decode_data) & 0xFFFFFF``) -- confirmed directly from
``subghz_protocol_decoder_renault_v1_feed``. This ``~`` is undoing a
complement that this specific Manchester level<->event mapping introduces
by construction, not an extra wire-level scramble the transmitter has to
apply: with the SHORT_HIGH/LONG_HIGH event selected when `level` is
physically high (the mapping this port's encoder's own bit-pair
convention -- bit=1 -> (High, Low); bit=0 -> (Low, High) -- requires, the
opposite choice VAG/PSA's own Manchester-FSM callers make for *their*
bit-pair convention/hardware polarity, re-derived empirically here rather
than assumed from their modules), every decoded bit comes out as the
logical complement of the bit that was actually transmitted -- so
``renault_v1_encoder_get_upload``'s literal, *un-inverted* calls
(``hitag2_encoder_add_bits(upload, &index, 1, HITAG2_HEADER_BITS)``, the
plain ``key``/``key_2``) are correct exactly as written in the C, and this
port's encoder transmits the same literal, un-inverted values -- see
``encode_with_key_renault_v1``. (An earlier draft of this port assumed the
encoder itself needed to pre-invert to compensate, by analogy with how
VAG/PSA's shared FSM constants are wired up; that produced a decoder that
silently dropped bits at the CheckSync/Data handoff whenever the header's
first physical half matched the sync pulse's trailing level, corrupting
every single frame deterministically -- re-deriving the event mapping
from a lossless single-field round-trip test, rather than trusting the
mapping by analogy, is what caught this.)

Decoder: a 3-state FSM (Reset -> CheckSync -> Data, NOT the continuous
sliding window Fiat V1 uses), with a *per-level adaptive* Manchester
threshold (``_data_threshold``/``_adapt_te``, both transliterated exactly
from ``hitag2_data_threshold``/``hitag2_adapt_te``) feeding the same
Flipper Manchester FSM already ported in vag.py/psa.py (copied here, not
imported -- self-contained modules). Reset waits for a 1150-2200us low
(``_HEADER_LOW_*``); CheckSync requires the following high to be
800-1150us and the prior low to still qualify, then arms the Manchester
FSM with ``te_high=120``/``te_low=150`` initial estimates and moves to
Data; Data classifies each edge Short/Long against its own level's
adaptive threshold, adapting that estimate toward the observed duration
whenever a Short event fires, aborts to Reset on any pulse >520us (while
re-dispatching that same edge through Reset's own header-low check, not
just resetting blindly), and ignores glitches <=49us. On a successful
104-bit accept, the FSM resets its bit counters and loops back into Data
(not Reset) rather than requiring a fresh header for an immediate repeat
-- replicated for fidelity even though ``decode_renault_v1()`` returns on
the first accepted frame regardless.

Only the 3 long (104-bit) frames per real TX burst are ever decoded; the
3 trailing 26-bit short frames (16-bit header + 10 bits of
``(data>>18)&0x3FF``, each followed by a 21500us gap) are encoder-only,
for fidelity with a real capture's framing -- ``hitag2_accept_frame`` is
never even reached for them since the decoder only commits at bit count
104. Like every other Manchester-framed port in this registry (VAG,
Honda V1, ...), the physical reality is that two adjacent same-level
pulse emissions merge into one observable pulse even though
renault_v1.c's own encoder never calls an explicit merge helper; this
port's encoder builds the full edge list first and merges adjacent
same-level pulses as a defensive final pass. This *is* empirically
necessary here: the 250-pair preamble's last half-bit is a LOW pulse and
every frame (long or short) begins with a LOW header pulse, so the
preamble/frame boundary merges every single time, with no bit-parity
dependency -- unlike PSA's intermittent, parity-dependent case, this one
is deterministic and would corrupt the very first header if skipped.

Known-keys/real-secret shape recap for this registry's convention: there
is no ``_KNOWN_KEYS`` table (unlike ``fiat_v1.py``) and no withheld
keystore file (unlike ``star_line.py``/``vag.py``) -- the only secret is
the per-session IV/seed, which ``hitag2_brute_force()`` resolves for real,
within a real, finite 2**18 search space. ``encode_with_key_renault_v1``'s
``key`` therefore carries, beyond the usual serial: an optional button
selector and an optional *chosen* 32-bit seed (standing in for "a seed
this port already recovered, or is choosing fresh" -- the same simplification
``hitag2_encrypt_frame`` makes for building a brand-new outgoing frame once
a seed is known/chosen, mirroring ``hitag2_build_iv``).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

# -- Timing (renault_v1.c's HITAG2_* constants) ------------------------------
_TE_US = 125
_HEADER_LOW_US = 1500
_HEADER_HIGH_US = 1000
_SHORT_GAP_US = 21500
_PREAMBLE_PAIRS = 250
_LONG_FRAMES = 3
_SHORT_FRAMES = 3

_HEADER_BITS = 16
_KEY_BITS = 64
_KEY2_BITS = 24
_SHORT_KEY_BITS = 10
_KEY_END_BITS = _HEADER_BITS + _KEY_BITS  # 80
_LONG_FRAME_BITS = _KEY_END_BITS + _KEY2_BITS  # 104

_HEADER_LOW_MIN_US = 1150
_HEADER_LOW_MAX_US = 2200
_HEADER_HIGH_MIN_US = 800
_HEADER_HIGH_MAX_US = 1150
_DATA_IGNORE_US = 49
_DATA_RESET_US = 520
_TE_HIGH_INIT_US = 120
_TE_LOW_INIT_US = 150

_BF_CANDIDATES = 0x40000  # HITAG2_BF_CANDIDATES, 2**18

_MASK64 = (1 << 64) - 1

_BUTTON_NAME_TABLE = ("Sync", "Lock", "Unlock", "??", "Trunk", "??", "??", "??", "Panic")
_BUTTONS = (1, 2, 4, 8)  # encoder's selectable named buttons


def _button_name(btn: int) -> str:
    return _BUTTON_NAME_TABLE[btn] if btn < len(_BUTTON_NAME_TABLE) else "??"


# -- Manchester FSM (lib/toolbox/manchester_decoder.c, transliterated --
# -- verbatim from vag.py/psa.py's own copy; self-contained per module) ----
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


def _data_threshold(te: int) -> int:
    """hitag2_data_threshold, transliterated exactly."""
    triple = te * 3
    if triple < 300:
        return 150
    if triple >= 422:
        return 210
    return triple // 2


def _adapt_te(te: int, duration: int) -> int:
    """hitag2_adapt_te, transliterated exactly."""
    mixed = te * 7 + duration
    if mixed < 560:
        return 70
    if mixed >= 1488:
        return 185
    return mixed // 8


def _is_header_low(duration: int) -> bool:
    return _HEADER_LOW_MIN_US <= duration <= _HEADER_LOW_MAX_US


# -- HITAG2 wire cipher (hitag2_filter/feedback/shift_state/shift_u32/ -----
# -- clock_cipher, transliterated verbatim -- same tables/masks as --------
# -- fiat_v1.py's cipher, independently re-ported per module isolation) ---


def _byte_bit(byte: int, bit: int) -> int:
    return (byte >> bit) & 1


def _truth(table: int, index: int) -> int:
    return (table >> index) & 1


def _filter_index(a: int, b: int, c: int, d: int) -> int:
    return ((a << 3) | (b << 2) | (c << 1) | d) & 0xFF


def hitag2_filter(state: list[int]) -> int:
    bb = _byte_bit
    group = _truth(0x2C79, _filter_index(bb(state[0], 1), bb(state[0], 2), bb(state[0], 4), bb(state[0], 5)))
    group |= _truth(0x6671, _filter_index(bb(state[1], 0), bb(state[1], 1), bb(state[1], 3), bb(state[1], 7))) << 1
    group |= _truth(0x6671, _filter_index(bb(state[3], 5), bb(state[2], 0), bb(state[2], 2), bb(state[2], 6))) << 2
    group |= _truth(0x6671, _filter_index(bb(state[4], 6), bb(state[3], 0), bb(state[3], 2), bb(state[3], 3))) << 3
    group |= _truth(0x2C79, _filter_index(bb(state[5], 1), bb(state[5], 3), bb(state[5], 4), bb(state[4], 5))) << 4
    return _truth(0x7907287B, group)


_FEEDBACK_MASKS = (0xB3, 0x80, 0x83, 0x22, 0x00, 0x73)


def _parity8(value: int) -> int:
    value &= 0xFF
    value ^= value >> 4
    value ^= value >> 2
    value ^= value >> 1
    return value & 1


def hitag2_feedback(state: list[int]) -> int:
    fb = 0
    for i in range(6):
        fb ^= _parity8(state[i] & _FEEDBACK_MASKS[i])
    return fb & 1


def _shift_state(state: list[int], input_bit: int) -> None:
    for i in range(5):
        state[i] = ((state[i] << 1) | (state[i + 1] >> 7)) & 0xFF
    state[5] = ((state[5] << 1) | (input_bit & 1)) & 0xFF


def _shift_u32(buf: list[int], inject: int) -> None:
    b0, b1, b2, b3 = buf
    buf[3] = ((b2 >> 7) | (b3 << 1)) & 0xFF
    buf[2] = ((b1 >> 7) | (b2 << 1)) & 0xFF
    buf[1] = ((b0 >> 7) | (b1 << 1)) & 0xFF
    buf[0] = ((b0 << 1) | (inject & 1)) & 0xFF


def hitag2_clock_cipher(state: list[int], iv_work: list[int], iv_orig: list[int]) -> None:
    """hitag2_clock_cipher, transliterated exactly -- mutates all three
    buffers (6/4/4 bytes) in place, same calling convention as the C."""
    for _ in range(32):
        filt = hitag2_filter(state)
        if iv_work[3] & 0x80:
            mix = 0 if filt else 1
        else:
            mix = 1 if filt else 0
        if iv_orig[3] & 0x80:
            mix ^= 5
        _shift_state(state, mix & 1)
        _shift_u32(iv_work, 0)
        _shift_u32(iv_orig, (mix >> 2) & 1)

    for _ in range(32):
        _shift_u32(iv_work, 0)
        if hitag2_filter(state):
            iv_work[0] |= 1
        _shift_state(state, hitag2_feedback(state))


def _extract_bits(value: int, lsb: int, width: int) -> int:
    return (value >> lsb) & ((1 << width) - 1)


def hitag2_serial_permute(serial: bytes) -> list[int]:
    """hitag2_serial_permute, transliterated byte-by-byte -- every C ``~x``
    is combined with an AND mask at the point of use (Python's bitwise NOT
    never truncates, but AND-ing with a small mask recovers the same low
    bits C's uint8_t/uint32_t casts would have kept, so no extra masking
    is needed except at each ``perm[i]`` assignment). Not algebraically
    simplified -- ported literally, per the port brief."""
    sn0, sn1, sn2, sn3 = serial[0], serial[1], serial[2], serial[3]
    perm = [0] * 6

    acc = ((sn0 >> 6) & 2) | ((sn1 >> 4) & 8) | _extract_bits(sn0 ^ 0x10, 4, 1)
    acc |= (~(sn0 << 2)) & 0x20
    acc |= (sn0 << 5) & 0x40
    acc |= (sn2 << 1) & 0x80
    acc |= (~(sn2 >> 5)) & 4
    acc |= (~(sn0 >> 2)) & 0x10
    perm[0] = acc & 0xFF

    sn1_inv_shr3 = ~(sn1 >> 3)
    sn3_inv_shl3 = ~(sn3 << 3)
    acc = _extract_bits(sn1, 5, 1) | (sn1_inv_shr3 & 4) | (sn0 & 0x20)
    acc |= sn3_inv_shl3 & 8
    acc |= (~(sn2 << 2)) & 0x10
    acc |= (~(sn2 << 3)) & 0x40
    acc |= 0x80
    perm[1] = acc & 0xFF

    sn0_shr3 = sn0 >> 3
    acc = _extract_bits(sn0, 2, 1) | (sn0_shr3 & 2) | ((~(sn3 >> 2)) & 4) | (sn1 & 0x10)
    acc |= (~(sn1 << 4)) & 0x20
    acc |= sn3_inv_shl3 & 0x40
    acc |= 0x80
    perm[2] = acc & 0xFF

    sn2_inv_shl6 = ~(sn2 << 6)
    acc = ((sn0 >> 2) & 2) | ((sn1 >> 3) & 8) | _extract_bits(sn2 ^ 0x20, 5, 1)
    acc |= (sn1 << 5) & 0x20
    acc |= (sn3 << 1) & 0x40
    acc |= (~sn0_shr3) & 4
    acc |= sn1_inv_shr3 & 0x10
    acc |= sn2_inv_shl6 & 0x80
    perm[3] = acc & 0xFF

    perm4_lo = ((sn3 << 2) & 8) | ((sn0 << 4) & 0x10) | _extract_bits(sn0 ^ 4, 2, 1)
    perm4_lo |= (~(sn3 >> 1)) & 2
    perm4_lo |= (~(sn1 >> 4)) & 4
    perm4_hi = (~(sn0 << 4)) & 0x20
    perm4_hi |= sn2_inv_shl6 & 0x40
    sn1_inv_shl3 = ~(sn1 << 3)
    perm4_hi |= sn1_inv_shl3 & 0x80
    perm[4] = (perm4_lo | perm4_hi) & 0xFF

    perm5 = ((sn3 >> 2) & 0x10) | ((sn2 >> 3) & 2) | ((~sn0) & 0x80)
    perm5 |= (~(sn0 << 3)) & 8
    perm5 |= (sn0 >> 2) & 0x10
    perm5 |= sn1_inv_shl3 & 0x20
    perm5 |= (sn3 >> 1) & 0x40
    perm5 |= (~(sn1 >> 1)) & 4
    perm[5] = perm5 & 0xFF

    return perm


def hitag2_build_iv(cnt: int, btn: int, seed: int) -> list[int]:
    """hitag2_build_iv, transliterated exactly."""
    iv0 = ((cnt << 4) & 0xF0) | (btn & 0x0F)
    iv1 = (cnt >> 4) & 0xFF
    iv2 = ((seed >> 8) & 0xF0) | ((cnt >> 12) & 0x0F)
    iv3 = seed & 0xFF
    return [iv0 & 0xFF, iv1, iv2, iv3]


def hitag2_encrypt_from_iv(serial_be: bytes, iv: list[int]) -> bytearray:
    """hitag2_encrypt_from_iv, transliterated exactly. Returns the 11-byte
    plain (not yet bit-inverted) frame, checksum already filled in."""
    perm = hitag2_serial_permute(serial_be)
    state = [serial_be[0], serial_be[1], serial_be[2], serial_be[3], perm[4], perm[5]]
    iv_work = [perm[0], perm[1], perm[2], perm[3]]
    iv_orig = list(iv)
    hitag2_clock_cipher(state, iv_work, iv_orig)

    hop0 = iv_work[0]
    hop1 = ((hop0 >> 7) | (iv_work[1] << 1)) & 0xFF
    hop2 = ((iv_work[1] >> 7) | (iv_work[2] << 1)) & 0xFF
    hop_ext = (((hop0 >> 6) & 1) | (hop1 << 1)) & 0xFF
    hop3 = ((iv_work[2] >> 7) | (iv_work[3] << 1)) & 0xFF
    hop4 = ((iv_work[3] >> 7) | (state[5] << 1)) & 0xFF
    hop1 = ((hop1 >> 7) | (hop2 << 1)) & 0xFF
    hop2 = ((hop2 >> 7) | (hop3 << 1)) & 0xFF
    hop3 = ((hop3 >> 7) | (hop4 << 1)) & 0xFF

    mix = (iv[1] << 4) | (iv[0] >> 4)
    mix = (mix | ((iv[2] << 12) & 0xFFFF)) & 0xFFFF

    out = bytearray(11)
    out[0], out[1], out[2], out[3] = serial_be[0], serial_be[1], serial_be[2], serial_be[3]
    out[4] = (((mix >> 6) & 0x0F) | ((iv[0] << 4) & 0xF0)) & 0xFF
    out[5] = ((hop3 & 3) | ((mix << 2) & 0xFC)) & 0xFF
    out[6] = hop2
    out[7] = hop1
    out[8] = hop_ext
    out[9] = ((hop0 << 2) | 2) & 0xFF
    out[10] = _frame_xor(out)
    return out


def _frame_xor(raw) -> int:
    value = 0
    for i in range(10):
        value ^= raw[i]
    return value & 0xFF


def _pack_raw(data: int, key2: int) -> bytearray:
    raw = bytearray(11)
    raw[0:8] = data.to_bytes(8, "big")
    raw[8] = (key2 >> 16) & 0xFF
    raw[9] = (key2 >> 8) & 0xFF
    raw[10] = key2 & 0xFF
    return raw


def _unpack_frame(data: int, key2: int) -> tuple[int, int, int, int, int]:
    raw = _pack_raw(data, key2)
    serial = (data >> 32) & 0xFFFFFFFF
    btn = (raw[4] >> 4) & 0x0F
    cnt10 = ((raw[4] & 0x0F) << 6) | (raw[5] >> 2)
    hop = ((raw[5] & 3) << 30) | (raw[6] << 22) | (raw[7] << 14) | (raw[8] << 6) | (raw[9] >> 2)
    tail = raw[9] & 3
    return serial, btn, cnt10, hop, tail


# -- Brute force (hitag2_bf_rearrange_dest/prepare/hop_matches/run, --------
# -- transliterated exactly -- a real, bounded 2**18 search) ---------------


def _bf_rearrange_dest(dest: bytearray) -> None:
    """hitag2_bf_rearrange_dest, transliterated exactly. Reused variable
    names (frame5/frame6/frame7 reassigned mid-function) are kept as-is
    and in the same statement order as the C -- not algebraically
    simplified, per the port brief."""
    frame4 = dest[6]
    frame5 = dest[5]
    frame6 = dest[4]
    frame7 = dest[3]
    frame8 = dest[2]
    frame9 = dest[1]

    hop0 = (((frame4 & 1) << 7) | (frame5 >> 1)) & 0xFF
    frame5 = (((frame5 & 1) << 7) | (frame6 >> 1)) & 0xFF
    hop0_hi = (hop0 >> 1) & 0xFF
    hop0 = hop0 & 1
    hop0 = ((hop0 << 7) | (frame5 >> 1)) & 0xFF
    frame6 = (((frame6 & 1) << 7) | (frame7 >> 1)) & 0xFF
    frame5 = (((frame5 & 1) << 7) | (frame6 >> 1)) & 0xFF
    dest[3] = frame5
    frame7 = (((frame7 & 1) << 7) | (frame8 >> 1)) & 0xFF
    hop2 = (((frame6 & 1) << 7) | (frame7 >> 1)) & 0xFF
    frame6 = (((frame8 & 1) << 7) | (frame9 >> 1)) & 0xFF
    dest[6] = (((frame9 & 1) << 7) | (frame4 >> 2)) & 0xFF
    dest[1] = (((frame7 & 1) << 7) | (frame6 >> 1)) & 0xFF
    dest[5] = (hop0_hi | (((frame4 >> 1) & 1) << 7)) & 0xFF
    dest[2] = hop2
    dest[4] = hop0


def _bf_prepare(frame: bytes) -> tuple[bytes, list[int], list[int], int, int]:
    """hitag2_bf_prepare, transliterated exactly."""
    dest = bytearray(frame[10 - i] for i in range(11))
    _bf_rearrange_dest(dest)

    hop_target = [dest[1], dest[2], dest[3], dest[4]]
    iv0 = ((frame[4] >> 4) | (dest[5] << 4)) & 0xFF
    fp = ((dest[5] >> 4) | ((dest[6] & 3) << 4)) & 0xFF

    serial_be = bytes(frame[0:4])
    perm = hitag2_serial_permute(serial_be)
    return serial_be, perm, hop_target, iv0, fp


def _bf_hop_matches(serial_be: bytes, perm: list[int], iv: list[int], hop_target: list[int]) -> bool:
    """hitag2_bf_hop_matches, transliterated exactly."""
    state = [serial_be[0], serial_be[1], serial_be[2], serial_be[3], perm[4], perm[5]]
    iv_work = [perm[0], perm[1], perm[2], perm[3]]
    iv_orig = list(iv)
    hitag2_clock_cipher(state, iv_work, iv_orig)
    return iv_work == hop_target


def hitag2_brute_force(frame: bytes, max_candidates: int = _BF_CANDIDATES) -> list[int] | None:
    """hitag2_brute_force_run (the decoder-side search), transliterated
    exactly -- a real, bounded search over `max_candidates` of the full
    0x40000 (2**18) IV space, returning the recovered 4-byte IV as soon as
    one reproduces the frame's hop, or None if the whole bounded range is
    exhausted without a match. `frame` is the 11-byte plain (already
    un-inverted) wire frame. `max_candidates` lets callers (tests, mainly)
    bound a guaranteed-miss search cheaply; `decode_renault_v1()` always
    uses the real, full `_BF_CANDIDATES` -- see module docstring."""
    serial_be, perm, hop_target, iv0, fp = _bf_prepare(frame)
    for cand in range(max_candidates):
        iv = [iv0, (fp | ((cand & 3) << 6)) & 0xFF, (cand >> 2) & 0xFF, (cand >> 10) & 0xFF]
        if _bf_hop_matches(serial_be, perm, iv, hop_target):
            return iv
    return None


def hitag2_seed_from_iv(iv) -> int:
    return ((iv[0] << 24) | (iv[1] << 16) | (iv[2] << 8) | iv[3]) & 0xFFFFFFFF


def hitag2_recovered_cnt(seed: int) -> int:
    """hitag2_apply_check_remote's HITAG2_RECOVERED_YES counter
    reconstruction, transliterated exactly -- a 16-bit epoch/counter
    distinct from the 10-bit cleartext cnt10 on the wire."""
    return (((seed >> 12) & 0xFF0) | ((seed << 4) & 0xF000) | (seed >> 28)) & 0xFFFF


# -- Decoder ------------------------------------------------------------------


class _Decoder:
    RESET, CHECK_SYNC, DATA = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.manchester_state = _M_RESET_STATE
        self.te_high = _TE_HIGH_INIT_US
        self.te_low = _TE_LOW_INIT_US
        self.decode_data = 0
        self.decode_count_bit = 0
        self.header = 0
        self.data = 0
        self.last_data: int | None = None
        self.last_data2: int | None = None
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return
        while True:
            if self.step == self.RESET:
                if (not level) and _is_header_low(duration):
                    self.te_last = duration
                    self.step = self.CHECK_SYNC
                return

            if self.step == self.CHECK_SYNC:
                if level:
                    if (
                        duration < _HEADER_HIGH_MIN_US
                        or duration > _HEADER_HIGH_MAX_US
                        or not _is_header_low(self.te_last)
                    ):
                        self.step = self.RESET
                        return
                    self.decode_data = 0
                    self.decode_count_bit = 0
                    self.manchester_state = _M_START1
                    self.te_high = _TE_HIGH_INIT_US
                    self.te_low = _TE_LOW_INIT_US
                    self.step = self.DATA
                    return
                self.step = self.RESET
                if _is_header_low(duration):
                    self.te_last = duration
                    self.step = self.CHECK_SYNC
                return

            # step == DATA
            if duration <= _DATA_IGNORE_US:
                return
            if duration > _DATA_RESET_US:
                self.step = self.RESET
                continue  # re-dispatch this same edge through Reset

            if level:
                te = self.te_high
            else:
                te = self.te_low
            if duration > _data_threshold(te):
                event = _M_EVENT_LONG_HIGH if level else _M_EVENT_LONG_LOW
            else:
                event = _M_EVENT_SHORT_HIGH if level else _M_EVENT_SHORT_LOW
                if level:
                    self.te_high = _adapt_te(te, duration)
                else:
                    self.te_low = _adapt_te(te, duration)

            self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
            if bit is None:
                return

            self.decode_data = (self.decode_data << 1) | (1 if bit else 0)
            self.decode_count_bit += 1

            if self.decode_count_bit == _HEADER_BITS:
                self.header = (~self.decode_data) & 0xFFFF
                self.decode_data = 0
                return
            if self.decode_count_bit == _KEY_END_BITS:
                self.data = (~self.decode_data) & _MASK64
                self.decode_data = 0
                return
            if self.decode_count_bit == _LONG_FRAME_BITS:
                key_2 = (~self.decode_data) & 0xFFFFFF
                if self._accept_frame(key_2):
                    self.result = self._build_result(key_2)
                self.decode_data = 0
                self.decode_count_bit = 0
                self.step = self.DATA
            return

    def _accept_frame(self, key_2: int) -> bool:
        if self.header != 1:
            return False
        raw = _pack_raw(self.data, key_2)
        if _frame_xor(raw) != raw[10]:
            return False
        if self.last_data == self.data and self.last_data2 == key_2:
            return False
        self.last_data = self.data
        self.last_data2 = key_2
        return True

    def _build_result(self, key_2: int) -> dict:
        serial, btn, cnt10, hop, tail = _unpack_frame(self.data, key_2)
        raw = bytes(_pack_raw(self.data, key_2))

        found_iv = hitag2_brute_force(raw)
        if found_iv is not None:
            seed = hitag2_seed_from_iv(found_iv)
            counter = hitag2_recovered_cnt(seed)
            recovered = "yes"
        else:
            seed = None
            counter = cnt10
            recovered = "bf_miss"

        return {
            "protocol": "Renault V1",
            "serial": serial,
            "counter": counter,
            "counter10": cnt10,
            "button": btn,
            "button_name": _button_name(btn),
            "bit_len": _LONG_FRAME_BITS,
            "te": _TE_US,
            "hop": hop,
            "tail": tail,
            "seed": seed,
            "recovered": recovered,
            "encrypted": recovered != "yes",
        }


def decode_renault_v1(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (renault_v1_encoder_get_upload, with the wire-inversion and ---
# -- defensive-merge fixes documented in the module docstring) -------------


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
            edges.append((True, _TE_US))
            edges.append((False, _TE_US))
        else:
            edges.append((False, _TE_US))
            edges.append((True, _TE_US))


def encode_with_key_renault_v1(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Renault V1 TX burst (3 long frames + 3 short frames,
    ``renault_v1_encoder_get_upload``). `key` layout (this registry's
    convention of packing extra fields past the serial -- see module
    docstring for why there is no known-keys selector here): `key[0:4]` is
    the 32-bit serial (big-endian, CLEARTEXT); `key[4]` (optional, default
    0) selects the button via `_BUTTONS[key[4] & 0x3]`; `key[5:9]`
    (optional, default 0) is the 32-bit IV seed -- the only secret this
    protocol has, which a caller must already have chosen/recovered (see
    `hitag2_brute_force`/`hitag2_seed_from_iv`). `counter` is the full
    16-bit rolling counter; only its low 10 bits (`counter & 0x3FF`) are
    ever visible in cleartext on the wire. `te` is accepted for interface
    compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _LONG_FRAME_BITS):
        return None
    if len(key) < 4:
        return None

    serial_be = bytes(key[0:4])
    button = _BUTTONS[key[4] & 0x3] if len(key) > 4 else _BUTTONS[0]
    seed = int.from_bytes(key[5:9], "big") if len(key) >= 9 else 0
    cnt = counter & 0xFFFF

    iv = hitag2_build_iv(cnt, button, seed)
    raw = hitag2_encrypt_from_iv(serial_be, iv)

    plain_data = int.from_bytes(bytes(raw[0:8]), "big")
    plain_key2 = (raw[8] << 16) | (raw[9] << 8) | raw[10]

    # Transmitted literally (matching renault_v1_encoder_get_upload exactly
    # -- see module docstring: the decoder's "~decode_data" is undoing a
    # complement that this port's specific Manchester event<->level mapping
    # naturally introduces, not an explicit wire-level inversion the
    # encoder needs to apply itself).
    wire_header = 1
    wire_data = plain_data
    wire_key2 = plain_key2
    short_key = (plain_data >> 18) & 0x3FF

    edges: list[tuple[bool, int]] = []
    for _ in range(_PREAMBLE_PAIRS):
        edges.append((True, _TE_US))
        edges.append((False, _TE_US))

    for _ in range(_LONG_FRAMES):
        edges.append((False, _HEADER_LOW_US))
        edges.append((True, _HEADER_HIGH_US))
        _add_bits(edges, wire_header, _HEADER_BITS)
        _add_bits(edges, wire_data, _KEY_BITS)
        _add_bits(edges, wire_key2, _KEY2_BITS)

    for _ in range(_SHORT_FRAMES):
        edges.append((False, _HEADER_LOW_US))
        edges.append((True, _HEADER_HIGH_US))
        _add_bits(edges, wire_header, _HEADER_BITS)
        _add_bits(edges, short_key, _SHORT_KEY_BITS)
        edges.append((False, _SHORT_GAP_US))

    merged = _merge_adjacent(edges)
    return " ".join(str(duration if level else -duration) for level, duration in merged)
