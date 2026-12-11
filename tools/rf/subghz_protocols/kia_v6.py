"""Kia V6 -- AES-128 rolling code (issue #265, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v6.c. Unlike every earlier Kia
module in this registry, V6 has no cleartext fields at all for serial,
button or counter -- they only exist inside a 16-byte AES-128-CBC-less
(single ECB block) ciphertext, keyed by two 64-bit manufacturer secrets
(`get_kia_v6_keystore_a/b()`) each XOR-masked with a fixed constant
before use as the AES key. flint ships no keystore database for this
secret (same documented departure as star_line.py / kia_v3_v4.py /
kia_v5.py), so decode_kia_v6() reports only what is recoverable without
any key: the `fx` field (packed directly into spare bits of the wire
frame, never encrypted) plus `"encrypted": True, "counter": None,
"hop": <undecrypted 144-bit frame, as (part1_lo, part1_hi, part2_lo,
part2_hi, part3)>`. A caller who *does* have both keystore halves can
call `decrypt_kia_v6(hop, keystore_a, keystore_b)` directly to recover
serial/button/counter/CRC and verify the AES round trip -- this is how
the tests below validate the encoder.

Bit encoding is again the "plain TE_SHORT Manchester pair per bit"
scheme, so this port reuses kia_v5.py's `_manchester_advance` (the real
`lib/toolbox/manchester_decoder.c` table, verified against a local
Momentum-Firmware checkout) rather than re-deriving or re-verifying it.

Frame structure (144 bits total, min_count_bit_for_found):
  - A long preamble (640 short pairs on the first burst, 38 on the
    second) feeds a pure header counter; the real decoder only inspects
    level/duration here, no bits are produced.
  - A 3-edge sync (LOW-short, HIGH-long, LOW-short) hands off into the
    data state. Critically, the real encoder builds this with `pp_emit`-
    style back-to-back same-level entries that are physically impossible
    on real RF (same issue as kia_v2.py/kia_v3_v4.py/kia_v5.py) -- the
    preamble's last LOW-short merges with the sync's first LOW-short
    into one LOW TE_LONG pulse, which is exactly what the real decoder's
    header_count>=601 + "LOW-long" check expects. This port's encoder
    merges adjacent same-sign entries globally for the same reason as
    kia_v5.py's encoder.
  - On entering the data state, the decoder manually injects 4 synthetic
    bits (`1,1,0,1`) that are never actually transmitted on the wire --
    they are a fixed prefix the real firmware hardcodes for the top 4
    bits of the first 64-bit word (the real ciphertext's own top 3 bits
    in that position are simply never sent; the encoder's bit loop for
    this word runs from bit 60 down to 0, not 63 down to 0). This port's
    decoder reproduces that fixed 4-bit injection exactly, and its
    encoder reproduces the same 60-bit-only transmission range.
  - The data state's Manchester machine carries over its persistent
    `ManchesterStateMid1` reset state from before the preamble (set once
    on RESET->WaitFirstHigh and never touched again until the frame
    commits), so -- same as kia_v5.py -- the very first data-state edge
    only completes a half-bit boundary with no bit emitted; this is
    handled automatically by reusing the same `_manchester_advance`
    state machine rather than being special-cased.
  - Every wire bit for part1/part2/part3 carries the bitwise complement
    of the real ciphertext bit (`(~word) >> shift & 1` on encode,
    `~accumulated` on decode) -- this port follows that directly.
  - The whole 144-bit frame (640-pair preamble + data) is transmitted
    twice per `encoder.repeat` cycle, back to back, with only a single
    LOW TE_LONG gap between them (second burst uses a 38-pair preamble
    instead of 640) and a final trailing LOW TE_LONG gap. This port's
    encoder reproduces both bursts and the trailing gap exactly, which
    is also what lets the decoder's genuinely-invalid-duration commit
    path ever fire for a single captured transmission (same "needs the
    next repeat's own edge, or trailing silence, to finish" pattern as
    every other protocol in this family).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse
from tools.rf.subghz_protocols.kia_v0 import _crc8_poly
from tools.rf.subghz_protocols.kia_v5 import (
    _MANCHESTER_LONG_HIGH,
    _MANCHESTER_LONG_LOW,
    _MANCHESTER_RESET_STATE,
    _MANCHESTER_SHORT_HIGH,
    _MANCHESTER_SHORT_LOW,
    _manchester_advance,
)

_TE_SHORT = 200
_TE_LONG = 400
_TE_DELTA = 100
_BIT_COUNT = 144
_PREAMBLE_PAIRS_1 = 640
_PREAMBLE_PAIRS_2 = 38
_HEADER_TRIGGER = 601
_KEYSTORE_BYTES = 8
_XOR_MASK_LOW = 0x84AF25FB
_XOR_MASK_HIGH = 0x638766AB

_AES_SBOX = bytes([
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
])

_AES_SBOX_INV = bytes([
    0x52, 0x09, 0x6a, 0xd5, 0x30, 0x36, 0xa5, 0x38, 0xbf, 0x40, 0xa3, 0x9e, 0x81, 0xf3, 0xd7, 0xfb,
    0x7c, 0xe3, 0x39, 0x82, 0x9b, 0x2f, 0xff, 0x87, 0x34, 0x8e, 0x43, 0x44, 0xc4, 0xde, 0xe9, 0xcb,
    0x54, 0x7b, 0x94, 0x32, 0xa6, 0xc2, 0x23, 0x3d, 0xee, 0x4c, 0x95, 0x0b, 0x42, 0xfa, 0xc3, 0x4e,
    0x08, 0x2e, 0xa1, 0x66, 0x28, 0xd9, 0x24, 0xb2, 0x76, 0x5b, 0xa2, 0x49, 0x6d, 0x8b, 0xd1, 0x25,
    0x72, 0xf8, 0xf6, 0x64, 0x86, 0x68, 0x98, 0x16, 0xd4, 0xa4, 0x5c, 0xcc, 0x5d, 0x65, 0xb6, 0x92,
    0x6c, 0x70, 0x48, 0x50, 0xfd, 0xed, 0xb9, 0xda, 0x5e, 0x15, 0x46, 0x57, 0xa7, 0x8d, 0x9d, 0x84,
    0x90, 0xd8, 0xab, 0x00, 0x8c, 0xbc, 0xd3, 0x0a, 0xf7, 0xe4, 0x58, 0x05, 0xb8, 0xb3, 0x45, 0x06,
    0xd0, 0x2c, 0x1e, 0x8f, 0xca, 0x3f, 0x0f, 0x02, 0xc1, 0xaf, 0xbd, 0x03, 0x01, 0x13, 0x8a, 0x6b,
    0x3a, 0x91, 0x11, 0x41, 0x4f, 0x67, 0xdc, 0xea, 0x97, 0xf2, 0xcf, 0xce, 0xf0, 0xb4, 0xe6, 0x73,
    0x96, 0xac, 0x74, 0x22, 0xe7, 0xad, 0x35, 0x85, 0xe2, 0xf9, 0x37, 0xe8, 0x1c, 0x75, 0xdf, 0x6e,
    0x47, 0xf1, 0x1a, 0x71, 0x1d, 0x29, 0xc5, 0x89, 0x6f, 0xb7, 0x62, 0x0e, 0xaa, 0x18, 0xbe, 0x1b,
    0xfc, 0x56, 0x3e, 0x4b, 0xc6, 0xd2, 0x79, 0x20, 0x9a, 0xdb, 0xc0, 0xfe, 0x78, 0xcd, 0x5a, 0xf4,
    0x1f, 0xdd, 0xa8, 0x33, 0x88, 0x07, 0xc7, 0x31, 0xb1, 0x12, 0x10, 0x59, 0x27, 0x80, 0xec, 0x5f,
    0x60, 0x51, 0x7f, 0xa9, 0x19, 0xb5, 0x4a, 0x0d, 0x2d, 0xe5, 0x7a, 0x9f, 0x93, 0xc9, 0x9c, 0xef,
    0xa0, 0xe0, 0x3b, 0x4d, 0xae, 0x2a, 0xf5, 0xb0, 0xc8, 0xeb, 0xbb, 0x3c, 0x83, 0x53, 0x99, 0x61,
    0x17, 0x2b, 0x04, 0x7e, 0xba, 0x77, 0xd6, 0x26, 0xe1, 0x69, 0x14, 0x63, 0x55, 0x21, 0x0c, 0x7d,
])

_AES_RCON = bytes([0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36])


def _gf_mul2(x: int) -> int:
    return (((x >> 7) * 0x1B) ^ (x << 1)) & 0xFF


def _aes_subbytes(state: bytearray) -> None:
    for i in range(16):
        state[i] = _AES_SBOX[state[i]]


def _aes_subbytes_inv(state: bytearray) -> None:
    for i in range(16):
        state[i] = _AES_SBOX_INV[state[i]]


def _aes_shiftrows(state: bytearray) -> None:
    state[1], state[5], state[9], state[13] = state[13], state[1], state[5], state[9]
    state[2], state[10] = state[10], state[2]
    state[6], state[14] = state[14], state[6]
    state[3], state[15], state[11], state[7] = state[7], state[3], state[15], state[11]


def _aes_shiftrows_inv(state: bytearray) -> None:
    state[13], state[9], state[5], state[1] = state[1], state[13], state[9], state[5]
    state[2], state[10] = state[10], state[2]
    state[6], state[14] = state[14], state[6]
    state[3], state[7], state[11], state[15] = state[15], state[3], state[7], state[11]


def _aes_mixcolumns(state: bytearray) -> None:
    for i in range(4):
        a, b, c, d = state[i * 4], state[i * 4 + 1], state[i * 4 + 2], state[i * 4 + 3]
        state[i * 4] = _gf_mul2(a) ^ _gf_mul2(b) ^ b ^ c ^ d
        state[i * 4 + 1] = a ^ _gf_mul2(b) ^ _gf_mul2(c) ^ c ^ d
        state[i * 4 + 2] = a ^ b ^ _gf_mul2(c) ^ _gf_mul2(d) ^ d
        state[i * 4 + 3] = _gf_mul2(a) ^ a ^ b ^ c ^ _gf_mul2(d)


def _aes_mixcolumns_inv(state: bytearray) -> None:
    for i in range(4):
        a, b, c, d = state[i * 4], state[i * 4 + 1], state[i * 4 + 2], state[i * 4 + 3]
        a2, a4, a8 = _gf_mul2(a), _gf_mul2(_gf_mul2(a)), _gf_mul2(_gf_mul2(_gf_mul2(a)))
        b2, b4, b8 = _gf_mul2(b), _gf_mul2(_gf_mul2(b)), _gf_mul2(_gf_mul2(_gf_mul2(b)))
        c2, c4, c8 = _gf_mul2(c), _gf_mul2(_gf_mul2(c)), _gf_mul2(_gf_mul2(_gf_mul2(c)))
        d2, d4, d8 = _gf_mul2(d), _gf_mul2(_gf_mul2(d)), _gf_mul2(_gf_mul2(_gf_mul2(d)))
        state[i * 4] = (a8 ^ a4 ^ a2) ^ (b8 ^ b2 ^ b) ^ (c8 ^ c4 ^ c) ^ (d8 ^ d)
        state[i * 4 + 1] = (a8 ^ a) ^ (b8 ^ b4 ^ b2) ^ (c8 ^ c2 ^ c) ^ (d8 ^ d4 ^ d)
        state[i * 4 + 2] = (a8 ^ a4 ^ a) ^ (b8 ^ b) ^ (c8 ^ c4 ^ c2) ^ (d8 ^ d2 ^ d)
        state[i * 4 + 3] = (a8 ^ a2 ^ a) ^ (b8 ^ b4 ^ b) ^ (c8 ^ c) ^ (d8 ^ d4 ^ d2)


def _aes_addroundkey(state: bytearray, round_key) -> None:
    for i in range(16):
        state[i] ^= round_key[i]


def _aes_key_expansion(key: bytes) -> bytearray:
    round_keys = bytearray(176)
    round_keys[:16] = key

    for i in range(4, 44):
        prev = (i - 1) * 4
        b0, b1, b2, b3 = round_keys[prev], round_keys[prev + 1], round_keys[prev + 2], round_keys[prev + 3]

        if i % 4 == 0:
            b0, b1, b2, b3 = (
                _AES_SBOX[b1] ^ _AES_RCON[(i // 4) - 1],
                _AES_SBOX[b2],
                _AES_SBOX[b3],
                _AES_SBOX[b0],
            )

        back = (i - 4) * 4
        b0 ^= round_keys[back]
        b1 ^= round_keys[back + 1]
        b2 ^= round_keys[back + 2]
        b3 ^= round_keys[back + 3]

        cur = i * 4
        round_keys[cur], round_keys[cur + 1], round_keys[cur + 2], round_keys[cur + 3] = b0, b1, b2, b3

    return round_keys


def _aes128_encrypt(expanded_key: bytearray, data: bytes) -> bytes:
    state = bytearray(data)
    _aes_addroundkey(state, expanded_key[0:16])
    for rnd in range(1, 10):
        _aes_subbytes(state)
        _aes_shiftrows(state)
        _aes_mixcolumns(state)
        _aes_addroundkey(state, expanded_key[rnd * 16:rnd * 16 + 16])
    _aes_subbytes(state)
    _aes_shiftrows(state)
    _aes_addroundkey(state, expanded_key[160:176])
    return bytes(state)


def _aes128_decrypt(expanded_key: bytearray, data: bytes) -> bytes:
    state = bytearray(data)
    _aes_addroundkey(state, expanded_key[160:176])
    for rnd in range(9, 0, -1):
        _aes_shiftrows_inv(state)
        _aes_subbytes_inv(state)
        _aes_addroundkey(state, expanded_key[rnd * 16:rnd * 16 + 16])
        _aes_mixcolumns_inv(state)
    _aes_shiftrows_inv(state)
    _aes_subbytes_inv(state)
    _aes_addroundkey(state, expanded_key[0:16])
    return bytes(state)


def _derive_aes_key(keystore_a: int, keystore_b: int) -> bytes:
    key = bytearray(16)
    for idx, keystore in enumerate((keystore_a, keystore_b)):
        hi = (keystore >> 32) & 0xFFFFFFFF
        lo = keystore & 0xFFFFFFFF
        lo ^= _XOR_MASK_LOW
        hi ^= _XOR_MASK_HIGH
        val64 = (hi << 32) | lo
        for i in range(8):
            key[idx * 8 + i] = (val64 >> (56 - i * 8)) & 0xFF
    return bytes(key)


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def encrypt_kia_v6(
    fx_field: int, serial: int, button: int, counter: int, keystore_a: int, keystore_b: int
) -> tuple[int, int, int, int, int]:
    """kia_v6_encrypt_payload, transliterated exactly. Returns
    (part1_lo, part1_hi, part2_lo, part2_hi, part3) -- all cleartext
    (not yet bit-complemented for the wire)."""
    plain = bytearray(16)
    plain[0] = fx_field & 0xFF
    plain[4] = (serial >> 16) & 0xFF
    plain[5] = (serial >> 8) & 0xFF
    plain[6] = serial & 0xFF
    plain[7] = button & 0x0F
    plain[8] = (counter >> 24) & 0xFF
    plain[9] = (counter >> 16) & 0xFF
    plain[10] = (counter >> 8) & 0xFF
    plain[11] = counter & 0xFF
    plain[12] = _AES_SBOX[counter & 0xFF]
    plain[15] = _crc8_poly(bytes(plain[:15]), poly=0x07, init=0xFF)

    aes_key = _derive_aes_key(keystore_a, keystore_b)
    expanded = _aes_key_expansion(aes_key)
    cipher = _aes128_encrypt(expanded, bytes(plain))

    fx_hi = 0x20 | (fx_field >> 4)
    fx_lo = fx_field & 0x0F
    part1_hi = (fx_hi << 24) | (fx_lo << 16) | (cipher[0] << 8) | cipher[1]
    part1_lo = (cipher[2] << 24) | (cipher[3] << 16) | (cipher[4] << 8) | cipher[5]
    part2_hi = (cipher[6] << 24) | (cipher[7] << 16) | (cipher[8] << 8) | cipher[9]
    part2_lo = (cipher[10] << 24) | (cipher[11] << 16) | (cipher[12] << 8) | cipher[13]
    part3 = (cipher[14] << 8) | cipher[15]
    return part1_lo, part1_hi, part2_lo, part2_hi, part3


def decrypt_kia_v6(
    hop: tuple[int, int, int, int, int], keystore_a: int, keystore_b: int
) -> dict:
    """kia_v6_decrypt, transliterated exactly. `hop` is the
    (part1_lo, part1_hi, part2_lo, part2_hi, part3) tuple from a
    decoded frame's "hop" field (already un-complemented)."""
    part1_lo, part1_hi, part2_lo, part2_hi, part3 = hop

    cipher = bytes([
        (part1_hi >> 8) & 0xFF,
        part1_hi & 0xFF,
        (part1_lo >> 24) & 0xFF,
        (part1_lo >> 16) & 0xFF,
        (part1_lo >> 8) & 0xFF,
        part1_lo & 0xFF,
        (part2_hi >> 24) & 0xFF,
        (part2_hi >> 16) & 0xFF,
        (part2_hi >> 8) & 0xFF,
        part2_hi & 0xFF,
        (part2_lo >> 24) & 0xFF,
        (part2_lo >> 16) & 0xFF,
        (part2_lo >> 8) & 0xFF,
        part2_lo & 0xFF,
        (part3 >> 8) & 0xFF,
        part3 & 0xFF,
    ])

    aes_key = _derive_aes_key(keystore_a, keystore_b)
    expanded = _aes_key_expansion(aes_key)
    plain = _aes128_decrypt(expanded, cipher)

    calculated_crc = _crc8_poly(plain[:15], poly=0x07, init=0xFF)
    stored_crc = plain[15]

    return {
        "serial": (plain[4] << 16) | (plain[5] << 8) | plain[6],
        "button": plain[7],
        "counter": (plain[8] << 24) | (plain[9] << 16) | (plain[10] << 8) | plain[11],
        "crc1": plain[12],
        "crc2": plain[15],
        "crc_ok": (calculated_crc ^ stored_crc) < 2,
    }


def _fx_field_from_part1_high(part1_high: int) -> int:
    fx_byte0 = (part1_high >> 24) & 0xFF
    fx_byte1 = (part1_high >> 16) & 0xFF
    return ((fx_byte0 & 0xF) << 4) | (fx_byte1 & 0xF)


class _KiaV6Decoder:
    RESET, WAIT_FIRST_HIGH, WAIT_LONG_HIGH, DATA = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.manchester_state = _MANCHESTER_RESET_STATE
        self.decoded_data = 0
        self.part1_low = 0
        self.part1_high = 0
        self.stored_part1_low = 0
        self.stored_part1_high = 0
        self.stored_part2_low = 0
        self.stored_part2_high = 0
        self.bit_count = 0
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_short(duration):
                self.step = self.WAIT_FIRST_HIGH
                self.te_last = duration
                self.header_count = 0
                self.manchester_state, _, _ = _manchester_advance(self.manchester_state, None)
            return

        if self.step == self.WAIT_FIRST_HIGH:
            if level:
                return
            is_short_edge = _is_short(duration)
            is_long_edge = _is_long(duration)
            if is_long_edge:
                if self.header_count >= _HEADER_TRIGGER:
                    self.header_count = 0
                    self.te_last = duration
                    self.step = self.WAIT_LONG_HIGH
                    return
            if not is_short_edge and not is_long_edge:
                self._reset()
                return
            if is_short_edge and _is_short(self.te_last):
                self.te_last = duration
                self.header_count += 1
                return
            self._reset()
            return

        if self.step == self.WAIT_LONG_HIGH:
            if not level:
                self._reset()
                return
            if not _is_long(duration) and not _is_short(duration):
                self._reset()
                return
            if not _is_long(self.te_last):
                self._reset()
                return

            self.decoded_data = 0
            self.bit_count = 0
            for synthetic_bit in (1, 1, 0, 1):
                self.decoded_data = (self.decoded_data << 1) | synthetic_bit
                self.bit_count += 1
            self.part1_low = self.decoded_data & 0xFFFFFFFF
            self.part1_high = (self.decoded_data >> 32) & 0xFFFFFFFF
            self.step = self.DATA
            return

        # step == DATA
        if _is_short(duration):
            event = _MANCHESTER_SHORT_HIGH if level else _MANCHESTER_SHORT_LOW
        elif _is_long(duration):
            event = _MANCHESTER_LONG_HIGH if level else _MANCHESTER_LONG_LOW
        else:
            self._reset()
            return

        self.manchester_state, got_bit, bit = _manchester_advance(self.manchester_state, event)
        if got_bit:
            low = self.part1_low
            new_low = ((low << 1) | (1 if bit else 0)) & 0xFFFFFFFF
            carry = (low >> 31) & 1
            new_high = ((self.part1_high << 1) | carry) & 0xFFFFFFFF

            self.part1_low = new_low
            self.part1_high = new_high
            self.decoded_data = (new_high << 32) | new_low
            self.bit_count += 1

            if self.bit_count == 0x40:
                self.stored_part1_low = (~new_low) & 0xFFFFFFFF
                self.stored_part1_high = (~new_high) & 0xFFFFFFFF
                self.part1_low = 0
                self.part1_high = 0
            elif self.bit_count == 0x80:
                self.stored_part2_low = (~new_low) & 0xFFFFFFFF
                self.stored_part2_high = (~new_high) & 0xFFFFFFFF
                self.part1_low = 0
                self.part1_high = 0

        self.te_last = duration

        if self.bit_count != _BIT_COUNT:
            return

        stored_part1_low = self.stored_part1_low
        stored_part1_high = self.stored_part1_high
        stored_part2_low = self.stored_part2_low
        stored_part2_high = self.stored_part2_high
        data_part3 = (~self.part1_low) & 0xFFFF

        fx_field = _fx_field_from_part1_high(stored_part1_high)

        self.result = {
            "protocol": "Kia V6",
            "manufacturer": "Kia",
            "bit_len": _BIT_COUNT,
            "te": _TE_SHORT,
            "fx": fx_field,
            "counter": None,
            "encrypted": True,
            "hop": (stored_part1_low, stored_part1_high, stored_part2_low, stored_part2_high, data_part3),
        }
        self.part1_low = 0
        self.part1_high = 0
        self.bit_count = 0
        self._reset()


def decode_kia_v6(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV6Decoder()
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
    out: list[int] = []
    for value in parts:
        if out and (out[-1] > 0) == (value > 0):
            out[-1] += value
        else:
            out.append(value)
    return out


def _encode_message(preamble_pairs: int, p1_lo: int, p1_hi: int, p2_lo: int, p2_hi: int, p3: int) -> list[int]:
    parts: list[int] = []
    for _ in range(preamble_pairs):
        parts += [_TE_SHORT, -_TE_SHORT]

    parts += [-_TE_SHORT, _TE_LONG, -_TE_SHORT]

    for b in range(60, -1, -1):
        word = p1_hi if b >= 32 else p1_lo
        shift = b - 32 if b >= 32 else b
        _emit_manchester_bit(parts, bool(((~word) >> shift) & 1))

    for b in range(63, -1, -1):
        word = p2_hi if b >= 32 else p2_lo
        shift = b - 32 if b >= 32 else b
        _emit_manchester_bit(parts, bool(((~word) >> shift) & 1))

    for b in range(15, -1, -1):
        _emit_manchester_bit(parts, bool(((~p3) >> b) & 1))

    return parts


def encode_with_key_kia_v6(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build two Kia V6 bursts carrying `key`'s leading 3 bytes as the
    24-bit serial and its trailing 16 bytes as the two 64-bit
    manufacturer keystore halves (the real secret -- see module
    docstring). Always encodes button=1 and fx=0 -- the
    _RollingProtocol interface has neither parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _BIT_COUNT):
        return None
    if len(key) != 3 + _KEYSTORE_BYTES * 2:
        return None

    serial = int.from_bytes(key[:3], "big")
    keystore_a = int.from_bytes(key[3:3 + _KEYSTORE_BYTES], "big")
    keystore_b = int.from_bytes(key[3 + _KEYSTORE_BYTES:], "big")
    button = 1
    fx_field = 0
    counter &= 0xFFFFFFFF

    p1_lo, p1_hi, p2_lo, p2_hi, p3 = encrypt_kia_v6(
        fx_field, serial, button, counter, keystore_a, keystore_b
    )

    parts = _encode_message(_PREAMBLE_PAIRS_1, p1_lo, p1_hi, p2_lo, p2_hi, p3)
    parts.append(-_TE_LONG)
    parts += _encode_message(_PREAMBLE_PAIRS_2, p1_lo, p1_hi, p2_lo, p2_hi, p3)
    parts.append(-_TE_LONG)

    return " ".join(str(p) for p in _merged(parts))
