"""KeeLoq block cipher — 32-bit block, 64-bit key, 528-round NLFSR.

Ported from ProtoPirate's `protocols/keeloq_common.h`
(subghz_protocol_keeloq_common_encrypt/decrypt), itself the standard
reference algorithm (https://en.wikipedia.org/wiki/KeeLoq). Pure functions,
no hardware/HAL dependency — see docs/superpowers/plans/2026-12-04-protopirate-port.md,
issue #243.
"""

_NLF = 0x3A5C742E
_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF


def _bit(x: int, n: int) -> int:
    return (x >> n) & 1


def _g5(x: int, a: int, b: int, c: int, d: int, e: int) -> int:
    return _bit(x, a) + _bit(x, b) * 2 + _bit(x, c) * 4 + _bit(x, d) * 8 + _bit(x, e) * 16


def encrypt(data: int, key: int) -> int:
    """32-bit plaintext block -> 32-bit ciphertext, under a 64-bit key."""
    x = data & _MASK32
    key &= _MASK64
    for r in range(528):
        bit = (_bit(x, 0) ^ _bit(x, 16) ^ _bit(key, r & 63) ^ _bit(_NLF, _g5(x, 1, 9, 20, 26, 31)))
        x = ((x >> 1) ^ (bit << 31)) & _MASK32
    return x


def decrypt(data: int, key: int) -> int:
    """32-bit ciphertext -> 32-bit plaintext, under a 64-bit key."""
    x = data & _MASK32
    key &= _MASK64
    for r in range(528):
        bit = (_bit(x, 31) ^ _bit(x, 15) ^ _bit(key, (15 - r) & 63) ^ _bit(_NLF, _g5(x, 0, 8, 19, 25, 30)))
        x = ((x << 1) & _MASK32) ^ bit
    return x
