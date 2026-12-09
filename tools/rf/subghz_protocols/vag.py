"""VAG (Volkswagen Group) — rolling code, four sub-variants (issue #253,
ProtoPirate port).

Ported from ProtoPirate's protocols/vag.c + aut64.c. VAG remotes send one of
four "vag_type" frames, over two physically distinct framings:

* T1/2 framing ("vag_type" 1 or 2): preamble = 220 (300us on / 300us off)
  pairs, then one extra 300us off (which physically merges with the last
  pair's trailing off into a single ~600us low pulse -- see "Merge" below),
  then a 300us on sync. Data is Manchester-coded at te_short=300: a 15-bit
  prefix (discarded after use -- it only exists to tell type 1 from type 2
  apart: 0x2F3F vs 0x2F1C), then 64 bits of Key1 and 16 bits of Key2, all
  bit-*inverted* before transmission (a quirk of this framing only).
* T3/4 framing ("vag_type" 3 or 4): preamble = 45 (500us on / 500us off)
  pairs, then one 1000us on, one 500us off, then 3 pairs of 750us
  on/off "sync", then Key1 (64 bits) + Key2 (16 bits) Manchester-coded at
  te_short=500, *not* inverted. No prefix -- vag_type 3 vs 4 is only
  disambiguated by which secret AUT64 key index successfully decrypts the
  block (we don't have a keystore, so we never do that promotion; this port
  always reports a T3/4 frame as vag_type 3).

Both framings carry the same 8-byte plaintext block (serial, 24-bit
counter, button-byte), encrypted with one of two ciphers depending on type:

* Type 2 uses **classic TEA** (32 rounds, delta=0x9E3779B9), keyed by a
  **hardcoded, public** schedule baked into VAG firmware itself
  (vag_tea_key_schedule, vag.c:115: 0x0B46502D 0x5E253718 0x2BF93A19
  0x622C1206). This is not a secret -- same category as Chrysler
  V0/Mazda V0 in this registry -- so decode_vag() fully decrypts type 2
  frames with zero external key material, and encode_with_key_vag() can
  build one from just a serial.
* Types 1/3/4 use **AUT64** (12-round SPN, aut64.c), keyed by a secret
  per-vehicle key (8 key-nibbles + an 8-byte pbox + a 16-byte sbox) that
  ProtoPirate itself only ships AES-encrypted (assets/keystore/vag) --
  flint has no master key to decrypt that keystore and does not attempt
  to source or embed one, matching star_line.py's policy for its KeeLoq
  manufacturer key. decode_vag() therefore can never recover the serial,
  counter or button byte for a type 1/3/4 frame -- note this *differs*
  from star_line's "fix half is cleartext" shape: for VAG, serial/counter
  and the button *byte* are packed into the same 8-byte block that gets
  encrypted, for every vag_type including type 2. What IS public for every
  type, regardless of cipher, is: vag_type (from framing), the brand/type
  byte (metadata that sits outside the encrypted block entirely -- VW,
  Audi, Seat, Skoda, or plain VW Passat), and the button, which is encoded
  in the clear as one of six fixed "dispatch byte" values in Key2's low
  byte (0x2A/0x1C/0x46 for T1/2, 0x2B/0x1D/0x47 for T3/4). decode_vag()
  reports that much for every type, plus "encrypted": True, "counter":
  None and the raw still-encrypted 8-byte "block" for types 1/3/4, the same
  shape as decode_star_line()'s unknown-key case.

encode_with_key_vag() picks its output type from `key`'s length (the
_RollingProtocol interface has no extra parameter to carry this): the
first 4 bytes of `key` are always the 32-bit serial; if that's all of
`key`, it builds a type 2 (TEA) frame under the public key above; if 16
more bytes follow, they're an AUT64 key in the firmware's own packed
format (aut64_unpack in aut64.c: byte 0 is an index, ignored here; bytes
1-4 are the 8 key-nibbles, 2 per byte; bytes 5-7 are the 8-entry pbox,
3 bits each; bytes 8-15 are the 16-entry sbox, 4 bits each) and it builds
a type 3 (AUT64, T3/4 framing) frame. Button is always Lock (2) -- same
simplification as every other rolling protocol here (no button parameter
in the interface). Type 1 (T1/2 framing + AUT64) and the type-3->4
promotion (which needs multiple candidate keys to try, since real
firmware disambiguates them by which key decrypts) are decode-only in
this port: encode only needs to exercise each framing/cipher combination
once, and type 1 shares T1/2's framing with type 2 (already covered) while
only swapping cipher, which the AUT64 path (type 3) already proves out.

Merge (the question the port instructions ask every Manchester-framed
protocol to settle): pp_emit_manchester_bit here calls plain pp_emit, not
pp_emit_merge -- so, as in Honda V1, the raw per-call upload buffer is NOT
pre-coalesced in the C source. But flint's own "signal data" strings are
physical edge lists (what a receiver would actually see), and two
consecutive same-level pp_emit calls really do produce one continuous
physical pulse -- there is no way to toggle a GPIO to the same level twice
in a row and have that be observable as two pulses. This matters
concretely here: T1/2's preamble ends with an explicit 300us off
immediately followed by another 300us off from pp_emit_short_pairs's last
pair -- those two literally only work as a frame (producing the ~600us
"gap" VAGDecoderStepPreamble1 requires to arm Data1) because they
physically merge. This port's encoder therefore builds the full raw pulse
list first (literal transliteration of every pp_emit/pp_emit_short_pairs/
pp_emit_manchester_bit call) and merges adjacent same-level pulses as a
final pass, mirroring physical transmission exactly; the decoder needs no
such step since it only ever consumes already-physical edges.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

# -- T1/2 framing timing (vag.c VAG_T12_*) -----------------------------------
_T12_TE_SHORT = 300
_T12_TE_LONG = 600
_T12_TE_DELTA = 100
_T12_GAP_DELTA = 200
_T12_PREAMBLE_MIN = 151

# -- T3/4 framing timing (vag.c VAG_T34_*) -----------------------------------
_T34_TE_SHORT = 500
_T34_TE_LONG = 1000
_T34_TE_DELTA = 100
_T34_LONG_DELTA = 200
_T34_SYNC = 750
_T34_SYNC_DELTA = 150
_T34_PREAMBLE_MIN = 31
_T34_SYNC_PAIRS = 3

_DATA_GAP_MIN = 4001
_TOTAL_BITS = 80
_KEY1_BITS = 64
_PREFIX_BITS = 15
_BIT_LIMIT = 96
_FRAME_PREFIX_T1 = 0x2F3F
_FRAME_PREFIX_T2 = 0x2F1C

_MASK64 = (1 << 64) - 1
_SERIAL_BYTES = 4
_AUT64_PACKED_KEY_BYTES = 16

# -- Manchester FSM (lib/toolbox/manchester_decoder.c, transliterated) ------
_M_START1, _M_MID1, _M_MID0, _M_START0 = 0, 1, 2, 3
_M_RESET_STATE = _M_MID1
_M_EVENT_SHORT_LOW, _M_EVENT_SHORT_HIGH = 0, 2
_M_EVENT_LONG_LOW, _M_EVENT_LONG_HIGH = 4, 6
_M_TRANSITIONS = (0b00000001, 0b10010001, 0b10011011, 0b11111011)


def _manchester_advance(state: int, event: int) -> tuple[int, bool | None]:
    """manchester_advance() for the non-reset events; reset is handled by
    callers directly (it's a pure "go to _M_RESET_STATE" with no data)."""
    new_state = (_M_TRANSITIONS[state] >> event) & 3
    if new_state == state:
        return _M_RESET_STATE, None
    if new_state == _M_MID0:
        return new_state, False
    if new_state == _M_MID1:
        return new_state, True
    return new_state, None


# -- TEA (classic, NOT XTEA) -- vag_tea_key_schedule is PUBLIC, hardcoded in --
# -- VAG firmware (vag.c:115) -- not a secret.                              --
_TEA_DELTA = 0x9E3779B9
_TEA_ROUNDS = 32
_TEA_KEY_SCHEDULE = (0x0B46502D, 0x5E253718, 0x2BF93A19, 0x622C1206)


def _u32(x: int) -> int:
    return x & 0xFFFFFFFF


def tea_decrypt(v0: int, v1: int, key_schedule=_TEA_KEY_SCHEDULE) -> tuple[int, int]:
    """vag_tea_decrypt, transliterated exactly (sum starts high and
    decreases, v1-then-v0 order per round)."""
    v0, v1 = _u32(v0), _u32(v1)
    sum_ = _u32(_TEA_DELTA * _TEA_ROUNDS)
    for _ in range(_TEA_ROUNDS):
        v1 = _u32(v1 - (_u32(_u32(v0 << 4) ^ (v0 >> 5)) + v0 ^ _u32(sum_ + key_schedule[(sum_ >> 11) & 3])))
        sum_ = _u32(sum_ - _TEA_DELTA)
        v0 = _u32(v0 - (_u32(_u32(v1 << 4) ^ (v1 >> 5)) + v1 ^ _u32(sum_ + key_schedule[sum_ & 3])))
    return v0, v1


def tea_encrypt(v0: int, v1: int, key_schedule=_TEA_KEY_SCHEDULE) -> tuple[int, int]:
    """vag_tea_encrypt, transliterated exactly (sum starts at 0 and
    increases, v0-then-v1 order per round)."""
    v0, v1 = _u32(v0), _u32(v1)
    sum_ = 0
    for _ in range(_TEA_ROUNDS):
        v0 = _u32(v0 + (_u32(_u32(v1 << 4) ^ (v1 >> 5)) + v1 ^ _u32(sum_ + key_schedule[sum_ & 3])))
        sum_ = _u32(sum_ + _TEA_DELTA)
        v1 = _u32(v1 + (_u32(_u32(v0 << 4) ^ (v0 >> 5)) + v0 ^ _u32(sum_ + key_schedule[(sum_ >> 11) & 3])))
    return v0, v1


# -- AUT64 (aut64.c, transliterated) -----------------------------------------
_AUT64_TABLE_LN = (
    (0x4, 0x5, 0x6, 0x7, 0x0, 0x1, 0x2, 0x3),
    (0x5, 0x4, 0x7, 0x6, 0x1, 0x0, 0x3, 0x2),
    (0x6, 0x7, 0x4, 0x5, 0x2, 0x3, 0x0, 0x1),
    (0x7, 0x6, 0x5, 0x4, 0x3, 0x2, 0x1, 0x0),
    (0x0, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7),
    (0x1, 0x0, 0x3, 0x2, 0x5, 0x4, 0x7, 0x6),
    (0x2, 0x3, 0x0, 0x1, 0x6, 0x7, 0x4, 0x5),
    (0x3, 0x2, 0x1, 0x0, 0x7, 0x6, 0x5, 0x4),
    (0x5, 0x4, 0x7, 0x6, 0x1, 0x0, 0x3, 0x2),
    (0x4, 0x5, 0x6, 0x7, 0x0, 0x1, 0x2, 0x3),
    (0x7, 0x6, 0x5, 0x4, 0x3, 0x2, 0x1, 0x0),
    (0x6, 0x7, 0x4, 0x5, 0x2, 0x3, 0x0, 0x1),
)

_AUT64_TABLE_UN = (
    (0x1, 0x0, 0x3, 0x2, 0x5, 0x4, 0x7, 0x6),
    (0x0, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7),
    (0x3, 0x2, 0x1, 0x0, 0x7, 0x6, 0x5, 0x4),
    (0x2, 0x3, 0x0, 0x1, 0x6, 0x7, 0x4, 0x5),
    (0x5, 0x4, 0x7, 0x6, 0x1, 0x0, 0x3, 0x2),
    (0x4, 0x5, 0x6, 0x7, 0x0, 0x1, 0x2, 0x3),
    (0x7, 0x6, 0x5, 0x4, 0x3, 0x2, 0x1, 0x0),
    (0x6, 0x7, 0x4, 0x5, 0x2, 0x3, 0x0, 0x1),
    (0x3, 0x2, 0x1, 0x0, 0x7, 0x6, 0x5, 0x4),
    (0x2, 0x3, 0x0, 0x1, 0x6, 0x7, 0x4, 0x5),
    (0x1, 0x0, 0x3, 0x2, 0x5, 0x4, 0x7, 0x6),
    (0x0, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7),
)

_AUT64_TABLE_OFFSET = (
    0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0,
    0x0, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7, 0x8, 0x9, 0xA, 0xB, 0xC, 0xD, 0xE, 0xF,
    0x0, 0x2, 0x4, 0x6, 0x8, 0xA, 0xC, 0xE, 0x3, 0x1, 0x7, 0x5, 0xB, 0x9, 0xF, 0xD,
    0x0, 0x3, 0x6, 0x5, 0xC, 0xF, 0xA, 0x9, 0xB, 0x8, 0xD, 0xE, 0x7, 0x4, 0x1, 0x2,
    0x0, 0x4, 0x8, 0xC, 0x3, 0x7, 0xB, 0xF, 0x6, 0x2, 0xE, 0xA, 0x5, 0x1, 0xD, 0x9,
    0x0, 0x5, 0xA, 0xF, 0x7, 0x2, 0xD, 0x8, 0xE, 0xB, 0x4, 0x1, 0x9, 0xC, 0x3, 0x6,
    0x0, 0x6, 0xC, 0xA, 0xB, 0xD, 0x7, 0x1, 0x5, 0x3, 0x9, 0xF, 0xE, 0x8, 0x2, 0x4,
    0x0, 0x7, 0xE, 0x9, 0xF, 0x8, 0x1, 0x6, 0xD, 0xA, 0x3, 0x4, 0x2, 0x5, 0xC, 0xB,
    0x0, 0x8, 0x3, 0xB, 0x6, 0xE, 0x5, 0xD, 0xC, 0x4, 0xF, 0x7, 0xA, 0x2, 0x9, 0x1,
    0x0, 0x9, 0x1, 0x8, 0x2, 0xB, 0x3, 0xA, 0x4, 0xD, 0x5, 0xC, 0x6, 0xF, 0x7, 0xE,
    0x0, 0xA, 0x7, 0xD, 0xE, 0x4, 0x9, 0x3, 0xF, 0x5, 0x8, 0x2, 0x1, 0xB, 0x6, 0xC,
    0x0, 0xB, 0x5, 0xE, 0xA, 0x1, 0xF, 0x4, 0x7, 0xC, 0x2, 0x9, 0xD, 0x6, 0x8, 0x3,
    0x0, 0xC, 0xB, 0x7, 0x5, 0x9, 0xE, 0x2, 0xA, 0x6, 0x1, 0xD, 0xF, 0x3, 0x4, 0x8,
    0x0, 0xD, 0x9, 0x4, 0x1, 0xC, 0x8, 0x5, 0x2, 0xF, 0xB, 0x6, 0x3, 0xE, 0xA, 0x7,
    0x0, 0xE, 0xF, 0x1, 0xD, 0x3, 0x2, 0xC, 0x9, 0x7, 0x6, 0x8, 0x4, 0xA, 0xB, 0x5,
    0x0, 0xF, 0xD, 0x2, 0x9, 0x6, 0x4, 0xB, 0x1, 0xE, 0xC, 0x3, 0x8, 0x7, 0x5, 0xA,
)

_AUT64_TABLE_SUB = (0x0, 0x1, 0x9, 0xE, 0xD, 0xB, 0x7, 0x6, 0xF, 0x2, 0xC, 0x5, 0xA, 0x4, 0x3, 0x8)

# An AUT64 key is (key_nibbles: 8 ints 0-15, pbox: 8-entry permutation of
# 0-7, sbox: 16-entry permutation of 0-15) -- struct aut64_key minus the
# keystore "index" field, which this port has no use for.
Aut64Key = tuple


def _aut64_key_nibble(key_nibbles, nibble: int, table_row, iteration: int) -> int:
    key_value = key_nibbles[table_row[iteration]]
    return _AUT64_TABLE_OFFSET[((key_value << 4) | nibble) & 0xFF]


def _aut64_round_key(key_nibbles, state: bytearray, round_n: int) -> int:
    hi = lo = 0
    for i in range(7):
        hi ^= _aut64_key_nibble(key_nibbles, state[i] >> 4, _AUT64_TABLE_UN[round_n], i)
        lo ^= _aut64_key_nibble(key_nibbles, state[i] & 0xF, _AUT64_TABLE_LN[round_n], i)
    return ((hi << 4) | lo) & 0xFF


def _aut64_final_byte_nibble(key_nibbles, table_row) -> int:
    key_value = key_nibbles[table_row[7]]
    return (_AUT64_TABLE_SUB[key_value] << 4) & 0xFF


def _aut64_encrypt_final_byte_nibble(key_nibbles, nibble: int, table_row) -> int:
    offset = _aut64_final_byte_nibble(key_nibbles, table_row)
    for i in range(16):
        if _AUT64_TABLE_OFFSET[(offset + i) & 0xFF] == nibble:
            return i
    return 0


def _aut64_decrypt_final_byte_nibble(key_nibbles, nibble: int, table_row, result: int) -> int:
    offset = _aut64_final_byte_nibble(key_nibbles, table_row)
    return _AUT64_TABLE_OFFSET[((result ^ nibble) + offset) & 0xFF]


def _aut64_encrypt_compress(key_nibbles, state: bytearray, round_n: int) -> int:
    rk = _aut64_round_key(key_nibbles, state, round_n)
    hi, lo = rk >> 4, rk & 0xF
    hi ^= _aut64_encrypt_final_byte_nibble(key_nibbles, state[7] >> 4, _AUT64_TABLE_UN[round_n])
    lo ^= _aut64_encrypt_final_byte_nibble(key_nibbles, state[7] & 0xF, _AUT64_TABLE_LN[round_n])
    return ((hi << 4) | lo) & 0xFF


def _aut64_decrypt_compress(key_nibbles, state: bytearray, round_n: int) -> int:
    rk = _aut64_round_key(key_nibbles, state, round_n)
    hi, lo = rk >> 4, rk & 0xF
    hi = _aut64_decrypt_final_byte_nibble(key_nibbles, state[7] >> 4, _AUT64_TABLE_UN[round_n], hi)
    lo = _aut64_decrypt_final_byte_nibble(key_nibbles, state[7] & 0xF, _AUT64_TABLE_LN[round_n], lo)
    return ((hi << 4) | lo) & 0xFF


def _aut64_substitute(sbox, byte: int) -> int:
    return ((sbox[byte >> 4] << 4) | sbox[byte & 0xF]) & 0xFF


def _aut64_permute_bytes(pbox, state: bytearray) -> None:
    result = [0] * 8
    for i in range(8):
        result[pbox[i]] = state[i]
    state[:] = result


def _aut64_permute_bits(pbox, byte: int) -> int:
    result = 0
    for i in range(8):
        if byte & (1 << i):
            result |= 1 << pbox[i]
    return result & 0xFF


def _aut64_reverse_box(box) -> tuple:
    reversed_box = [0] * len(box)
    for i, v in enumerate(box):
        reversed_box[v] = i
    return tuple(reversed_box)


def aut64_encrypt(key: "Aut64Key", message: bytearray) -> None:
    """aut64_encrypt, transliterated exactly: builds a locally-reversed key
    (inverse pbox/sbox, same key nibbles) and runs rounds 0->11 forward."""
    key_nibbles, pbox, sbox = key
    reverse_pbox = _aut64_reverse_box(pbox)
    reverse_sbox = _aut64_reverse_box(sbox)
    for round_n in range(12):
        _aut64_permute_bytes(reverse_pbox, message)
        message[7] = _aut64_encrypt_compress(key_nibbles, message, round_n)
        message[7] = _aut64_substitute(reverse_sbox, message[7])
        message[7] = _aut64_permute_bits(reverse_pbox, message[7])
        message[7] = _aut64_substitute(reverse_sbox, message[7])


def aut64_decrypt(key: "Aut64Key", message: bytearray) -> None:
    """aut64_decrypt, transliterated exactly: uses the original key and
    runs rounds 11->0 backward."""
    key_nibbles, pbox, sbox = key
    for round_n in range(11, -1, -1):
        message[7] = _aut64_substitute(sbox, message[7])
        message[7] = _aut64_permute_bits(pbox, message[7])
        message[7] = _aut64_substitute(sbox, message[7])
        message[7] = _aut64_decrypt_compress(key_nibbles, message, round_n)
        _aut64_permute_bytes(pbox, message)


def unpack_aut64_key(packed: bytes) -> "Aut64Key":
    """aut64_unpack, transliterated (minus the keystore "index" byte, which
    this port ignores -- see the module docstring for the packed layout)."""
    key_nibbles = [0] * 8
    for i in range(4):
        key_nibbles[i * 2] = packed[i + 1] >> 4
        key_nibbles[i * 2 + 1] = packed[i + 1] & 0xF

    pbox_bits = (packed[5] << 16) | (packed[6] << 8) | packed[7]
    pbox = [0] * 8
    for i in range(7, -1, -1):
        pbox[i] = pbox_bits & 0x7
        pbox_bits >>= 3

    sbox = [0] * 16
    for i in range(8):
        sbox[i * 2] = packed[i + 8] >> 4
        sbox[i * 2 + 1] = packed[i + 8] & 0xF

    return (tuple(key_nibbles), tuple(pbox), tuple(sbox))


# -- Public metadata (not secret -- see module docstring) -------------------
_BRAND_BY_TYPE_BYTE = {0x00: "VW Passat", 0xC0: "VW", 0xC1: "Audi", 0xC2: "Seat", 0xC3: "Skoda"}
_DISPATCH_T12 = {0x2A: 2, 0x1C: 1, 0x46: 4}  # button id: 1 Unlock, 2 Lock, 4 Boot
_DISPATCH_T34 = {0x2B: 2, 0x1D: 1, 0x47: 4}
_BUTTON_NAMES = {1: "Unlock", 2: "Lock", 4: "Boot"}


def _vag_btn_to_byte(btn: int, vag_type: int) -> int:
    if vag_type == 1:
        return btn
    return {1: 0x10, 2: 0x20, 4: 0x40}.get(btn, btn)


def _vag_dispatch_byte(btn_byte: int, vag_type: int) -> int:
    if vag_type in (1, 2):
        return {0x20: 0x2A, 2: 0x2A, 0x40: 0x46, 4: 0x46, 0x10: 0x1C, 1: 0x1C}.get(btn_byte, 0x2A)
    return {0x20: 0x2B, 2: 0x2B, 0x40: 0x47, 4: 0x47, 0x10: 0x1D, 1: 0x1D}.get(btn_byte, 0x2B)


# -- Decoder (subghz_protocol_decoder_vag_feed, transliterated) -------------


class _VagDecoder:
    (RESET, PREAMBLE1, DATA1, PREAMBLE2, SYNC2A, SYNC2B, SYNC2C, DATA2) = range(8)

    def __init__(self) -> None:
        self.step = self.RESET
        self.data = 0
        self.key1 = 0
        self.key2 = 0
        self.bit_count = 0
        self.header_count = 0
        self.mid_count = 0
        self.vag_type = 0
        self.te_last = 0
        self.manchester_state = _M_RESET_STATE
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        step = self.step
        if step == self.RESET:
            self._reset(level, duration)
        elif step == self.PREAMBLE1:
            self._preamble1(level, duration)
        elif step == self.DATA1:
            self._data1(level, duration)
        elif step == self.PREAMBLE2:
            self._preamble2(level, duration)
        elif step == self.SYNC2A:
            self._sync2a(level, duration)
        elif step == self.SYNC2B:
            self._sync2b(level, duration)
        elif step == self.SYNC2C:
            self._sync2c(level, duration)
        elif step == self.DATA2:
            self._data2(level, duration)
        else:
            self.step = self.RESET

    def _reset(self, level: bool, duration: int) -> None:
        if not level:
            return
        if abs(duration - _T12_TE_SHORT) < _T12_TE_DELTA:
            self.step = self.PREAMBLE1
        elif abs(duration - _T34_TE_SHORT) < _T34_TE_DELTA:
            self.step = self.PREAMBLE2
        else:
            return
        self.data = 0
        self.header_count = 0
        self.mid_count = 0
        self.bit_count = 0
        self.vag_type = 0
        self.te_last = duration
        self.manchester_state = _M_RESET_STATE

    def _preamble1(self, level: bool, duration: int) -> None:
        if level:
            return
        if abs(duration - _T12_TE_SHORT) < _T12_TE_DELTA:
            if abs(self.te_last - _T12_TE_SHORT) < _T12_TE_DELTA:
                self.te_last = duration
                self.header_count += 1
            else:
                self.step = self.RESET
            return
        self.step = self.RESET
        if self.header_count < _T12_PREAMBLE_MIN:
            return
        if abs(duration - _T12_TE_LONG) >= _T12_GAP_DELTA:
            return
        if abs(self.te_last - _T12_TE_SHORT) >= _T12_TE_DELTA:
            return
        self.step = self.DATA1

    def _data1(self, level: bool, duration: int) -> None:
        if self.bit_count >= _BIT_LIMIT:
            self.step = self.RESET
            return

        got_pulse = False
        event: int = 0
        if abs(duration - _T12_TE_SHORT) < _T12_TE_DELTA:
            event = _M_EVENT_SHORT_LOW if level else _M_EVENT_SHORT_HIGH
            got_pulse = True
        elif duration > _T12_TE_SHORT + _T12_TE_DELTA and abs(duration - _T12_TE_LONG) < _T12_GAP_DELTA:
            event = _M_EVENT_LONG_LOW if level else _M_EVENT_LONG_HIGH
            got_pulse = True

        if got_pulse and self.bit_count < _BIT_LIMIT:
            self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
            if bit is not None:
                self.data = (self.data << 1) | (1 if bit else 0)
                self.bit_count += 1
                if self.bit_count == _PREFIX_BITS:
                    prefix = self.data & 0x7FFF
                    if prefix == _FRAME_PREFIX_T1:
                        self.data = 0
                        self.bit_count = 0
                        self.vag_type = 1
                    elif prefix == _FRAME_PREFIX_T2:
                        self.data = 0
                        self.bit_count = 0
                        self.vag_type = 2
                elif self.bit_count == _KEY1_BITS:
                    self.key1 = (~self.data) & _MASK64
                    self.data = 0
            return

        if level:
            return
        if duration < _DATA_GAP_MIN:
            return
        if self.bit_count == _TOTAL_BITS:
            self.key2 = (~self.data) & 0xFFFF
            self._finalize()
        self.data = 0
        self.bit_count = 0
        self.step = self.RESET

    def _preamble2(self, level: bool, duration: int) -> None:
        if not level:
            if abs(duration - _T34_TE_SHORT) < _T34_TE_DELTA and abs(self.te_last - _T34_TE_SHORT) < _T34_TE_DELTA:
                self.te_last = duration
                self.header_count += 1
            else:
                self.step = self.RESET
            return
        if self.header_count < _T34_PREAMBLE_MIN:
            return
        if abs(duration - _T34_TE_LONG) >= _T34_LONG_DELTA:
            return
        if abs(self.te_last - _T34_TE_SHORT) >= _T34_TE_DELTA:
            return
        self.te_last = duration
        self.step = self.SYNC2A

    def _sync2a(self, level: bool, duration: int) -> None:
        if (not level) and abs(duration - _T34_TE_SHORT) < _T34_TE_DELTA and abs(self.te_last - _T34_TE_LONG) < _T34_LONG_DELTA:
            self.te_last = duration
            self.step = self.SYNC2B
        else:
            self.step = self.RESET

    def _sync2b(self, level: bool, duration: int) -> None:
        if level and abs(duration - _T34_SYNC) < _T34_SYNC_DELTA:
            self.te_last = duration
            self.step = self.SYNC2C
        else:
            self.step = self.RESET

    def _sync2c(self, level: bool, duration: int) -> None:
        if (not level) and abs(duration - _T34_SYNC) < _T34_SYNC_DELTA and abs(self.te_last - _T34_SYNC) < _T34_SYNC_DELTA:
            self.mid_count += 1
            self.step = self.SYNC2B
            if self.mid_count == _T34_SYNC_PAIRS:
                self.data = 1
                self.bit_count = 1
                self.manchester_state = _M_RESET_STATE
                self.step = self.DATA2
        else:
            self.step = self.RESET

    def _data2(self, level: bool, duration: int) -> None:
        got_pulse = False
        event: int = 0
        if abs(duration - _T34_TE_SHORT) < _T34_TE_DELTA:
            event = _M_EVENT_SHORT_LOW if level else _M_EVENT_SHORT_HIGH
            got_pulse = True
        elif abs(duration - _T34_TE_LONG) < _T34_LONG_DELTA:
            event = _M_EVENT_LONG_LOW if level else _M_EVENT_LONG_HIGH
            got_pulse = True

        if got_pulse:
            self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
            if bit is not None:
                self.data = (self.data << 1) | (1 if bit else 0)
                self.bit_count += 1
                if self.bit_count == _KEY1_BITS:
                    self.key1 = self.data & _MASK64
                    self.data = 0

        if self.bit_count != _TOTAL_BITS:
            return
        self.key2 = self.data & 0xFFFF
        self.vag_type = 3
        self._finalize()
        self.data = 0
        self.bit_count = 0
        self.step = self.RESET

    def _finalize(self) -> None:
        if self.vag_type not in (1, 2, 3, 4):
            return

        key1_bytes = self.key1.to_bytes(8, "big")
        type_byte = key1_bytes[0]
        key2_hi = (self.key2 >> 8) & 0xFF
        dispatch = self.key2 & 0xFF
        block = bytes(key1_bytes[1:8]) + bytes([key2_hi])
        brand = _BRAND_BY_TYPE_BYTE.get(type_byte, "VAG")

        if self.vag_type in (1, 2):
            button = _DISPATCH_T12.get(dispatch)
        else:
            button = _DISPATCH_T34.get(dispatch)
        if button is None:
            return  # dispatch byte isn't one of the known public values -- garbage/noise

        result = {
            "protocol": "VAG",
            "manufacturer": brand,
            "vag_type": self.vag_type,
            "key": self.key1,
            "key2": self.key2,
            "bit_len": _TOTAL_BITS,
            "te": _T12_TE_SHORT if self.vag_type in (1, 2) else _T34_TE_SHORT,
            "brand": brand,
            "dispatch_byte": dispatch,
            "button": button,
            "button_name": _BUTTON_NAMES.get(button, "Unkn"),
            "serial": None,
            "counter": None,
            "encrypted": True,
            "block": block,
        }

        if self.vag_type == 2:
            v0 = int.from_bytes(block[0:4], "big")
            v1 = int.from_bytes(block[4:8], "big")
            dv0, dv1 = tea_decrypt(v0, v1)
            dec = dv0.to_bytes(4, "big") + dv1.to_bytes(4, "big")
            dec_btn = (dec[7] >> 4) & 0xF
            expected_btn = (dispatch >> 4) & 0xF
            if dec_btn != expected_btn and not (dec[7] == 0 and expected_btn == 2):
                return  # TEA output doesn't match the public dispatch byte -- reject
            final_button = dec_btn or button
            result["serial"] = int.from_bytes(dec[0:4], "big")
            result["counter"] = dec[4] | (dec[5] << 8) | (dec[6] << 16)
            result["button"] = final_button
            result["button_name"] = _BUTTON_NAMES.get(final_button, "Unkn")
            result["encrypted"] = False

        self.result = result


def decode_vag(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _VagDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


# -- Encoder (vag_encoder_build_type2 / vag_encoder_build_type3_4) ----------

_TYPE_BYTE_DEFAULT = 0xC0  # "VW" -- public brand metadata, picked arbitrarily
_FRAME_PREFIX_TX_T2 = 0xAF1C  # 16-bit prefix actually transmitted for type 2
_ENCODE_BTN = 2  # Lock -- fixed, interface has no button parameter


def _emit(raw: list[tuple[bool, int]], level: bool, duration: int) -> None:
    raw.append((level, duration))


def _emit_short_pairs(raw: list[tuple[bool, int]], te: int, count: int) -> None:
    for _ in range(count):
        _emit(raw, True, te)
        _emit(raw, False, te)


def _emit_manchester_bit(raw: list[tuple[bool, int]], bit: int, te: int) -> None:
    _emit(raw, bool(bit), te)
    _emit(raw, not bool(bit), te)


def _merge_adjacent(raw: list[tuple[bool, int]]) -> list[tuple[bool, int]]:
    """Physical-edge merge of consecutive same-level pulses -- see the
    module docstring's "Merge" section for why this is required."""
    merged: list[tuple[bool, int]] = []
    for level, duration in raw:
        if merged and merged[-1][0] == level:
            merged[-1] = (level, merged[-1][1] + duration)
        else:
            merged.append((level, duration))
    return merged


def _format_edges(edges: list[tuple[bool, int]]) -> str:
    return " ".join(str(duration if level else -duration) for level, duration in edges)


def _build_block(serial: int, counter: int, btn_byte: int) -> bytearray:
    block = bytearray(8)
    block[0:4] = serial.to_bytes(4, "big")
    block[4] = counter & 0xFF
    block[5] = (counter >> 8) & 0xFF
    block[6] = (counter >> 16) & 0xFF
    block[7] = btn_byte
    return block


def _build_type2_frame(serial: int, counter: int) -> str:
    btn_byte = _vag_btn_to_byte(_ENCODE_BTN, 2)
    dispatch = _vag_dispatch_byte(btn_byte, 2)
    block = _build_block(serial, counter, btn_byte)

    v0 = int.from_bytes(block[0:4], "big")
    v1 = int.from_bytes(block[4:8], "big")
    ev0, ev1 = tea_encrypt(v0, v1)
    enc = ev0.to_bytes(4, "big") + ev1.to_bytes(4, "big")

    key1_high = (_TYPE_BYTE_DEFAULT << 24) | (enc[0] << 16) | (enc[1] << 8) | enc[2]
    key1_low = (enc[3] << 24) | (enc[4] << 16) | (enc[5] << 8) | enc[6]
    key2 = ((enc[7] & 0xFF) << 8) | dispatch
    key1 = (key1_high << 32) | key1_low
    key1_inv = (~key1) & _MASK64
    key2_inv = (~key2) & 0xFFFF

    raw: list[tuple[bool, int]] = []
    _emit_short_pairs(raw, 300, 220)
    _emit(raw, False, 300)
    _emit(raw, True, 300)
    for i in range(15, -1, -1):
        _emit_manchester_bit(raw, (_FRAME_PREFIX_TX_T2 >> i) & 1, 300)
    for i in range(63, -1, -1):
        _emit_manchester_bit(raw, (key1_inv >> i) & 1, 300)
    for i in range(15, -1, -1):
        _emit_manchester_bit(raw, (key2_inv >> i) & 1, 300)
    _emit(raw, False, 6000)

    return _format_edges(_merge_adjacent(raw))


def _build_type3_frame(serial: int, counter: int, aut_key: "Aut64Key") -> str:
    btn_byte = _vag_btn_to_byte(_ENCODE_BTN, 3)
    dispatch = _vag_dispatch_byte(btn_byte, 3)
    block = _build_block(serial, counter, btn_byte)

    enc = bytearray(block)
    aut64_encrypt(aut_key, enc)

    key1_high = (_TYPE_BYTE_DEFAULT << 24) | (enc[0] << 16) | (enc[1] << 8) | enc[2]
    key1_low = (enc[3] << 24) | (enc[4] << 16) | (enc[5] << 8) | enc[6]
    key2 = ((enc[7] & 0xFF) << 8) | dispatch
    key1 = (key1_high << 32) | key1_low  # NOT inverted for T3/4

    raw: list[tuple[bool, int]] = []
    for _ in range(2):
        _emit_short_pairs(raw, 500, 45)
        _emit(raw, True, 1000)
        _emit(raw, False, 500)
        _emit_short_pairs(raw, 750, 3)
        for i in range(63, -1, -1):
            _emit_manchester_bit(raw, (key1 >> i) & 1, 500)
        for i in range(15, -1, -1):
            _emit_manchester_bit(raw, (key2 >> i) & 1, 500)
        _emit(raw, False, 10000)

    return _format_edges(_merge_adjacent(raw))


def encode_with_key_vag(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one VAG frame. `key`'s first 4 bytes are the 32-bit serial.
    With nothing else, builds a type 2 (TEA, T1/2 framing) frame under the
    public key schedule above. With 16 more bytes -- an AUT64 key in the
    firmware's own packed format, see unpack_aut64_key()/the module
    docstring -- builds a type 3 (AUT64, T3/4 framing) frame instead.
    Always encodes button=Lock -- the _RollingProtocol interface has no
    button parameter. `te` is accepted for interface compatibility but
    unused: timings are fixed constants.
    """
    if bits not in (0, _TOTAL_BITS):
        return None
    if len(key) < _SERIAL_BYTES:
        return None

    serial = int.from_bytes(key[:_SERIAL_BYTES], "big") & 0xFFFFFFFF
    counter &= 0xFFFFFF
    aut64_part = key[_SERIAL_BYTES:]

    if len(aut64_part) >= _AUT64_PACKED_KEY_BYTES:
        aut_key = unpack_aut64_key(aut64_part[:_AUT64_PACKED_KEY_BYTES])
        return _build_type3_frame(serial, counter, aut_key)
    return _build_type2_frame(serial, counter)
