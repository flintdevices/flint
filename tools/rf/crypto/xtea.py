"""XTEA block cipher — two 32-bit words, 128-bit key (4x32), 32 rounds.

Ported from ProtoPirate's `protocols/psa_crypto.c` (psa_crypto_tea_encrypt)
and `protocols/psa_crypto_bf.c` (bruteforce_tea_decrypt). Pure functions,
no hardware/HAL dependency, no PSA-specific framing (byte packing/CRC stays
in the PSA protocol issue that consumes this) — see
docs/superpowers/plans/2026-12-04-protopirate-port.md, issue #243.
"""

_DELTA = 0x9E3779B9
_ROUNDS = 32
_MASK32 = 0xFFFFFFFF


def _mix(a: int, b: int) -> int:
    """((a >> 5) ^ (a << 4)) + b, truncated to 32 bits at each C-equivalent step."""
    shifted = ((a >> 5) ^ (a << 4)) & _MASK32
    return (shifted + b) & _MASK32


def encrypt_block(v0: int, v1: int, key: "tuple[int, int, int, int]") -> "tuple[int, int]":
    v0, v1 = v0 & _MASK32, v1 & _MASK32
    total = 0
    for _ in range(_ROUNDS):
        temp = (key[total & 3] + total) & _MASK32
        total = (total + _DELTA) & _MASK32
        v0 = (v0 + (temp ^ _mix(v1, v1))) & _MASK32
        temp = (key[(total >> 11) & 3] + total) & _MASK32
        v1 = (v1 + (temp ^ _mix(v0, v0))) & _MASK32
    return v0, v1


def decrypt_block(v0: int, v1: int, key: "tuple[int, int, int, int]") -> "tuple[int, int]":
    v0, v1 = v0 & _MASK32, v1 & _MASK32
    total = (_DELTA * _ROUNDS) & _MASK32
    for _ in range(_ROUNDS):
        temp = (key[(total >> 11) & 3] + total) & _MASK32
        total = (total - _DELTA) & _MASK32
        v1 = (v1 - (temp ^ _mix(v0, v0))) & _MASK32
        temp = (key[total & 3] + total) & _MASK32
        v0 = (v0 - (temp ^ _mix(v1, v1))) & _MASK32
    return v0, v1
