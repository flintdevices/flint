"""Round-trip + known-vector tests for tools/rf/crypto/ (issue #243).

Pure-function ciphers, no HAL/mock involved -- FLINT_MOCK_HAL is irrelevant
here but set for consistency with the rest of the suite.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from tools.rf.crypto import aes128, aut64, hitag2, keeloq, xtea

# --- KeeLoq ------------------------------------------------------------------


def test_keeloq_round_trip():
    key = 0x5CEC6701E54F0000
    for data in (0x00000000, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF):
        assert keeloq.decrypt(keeloq.encrypt(data, key), key) == data


def test_keeloq_encrypt_changes_the_block():
    key = 0xA5A5A5A5A5A5A5A5
    assert keeloq.encrypt(0x12345678, key) != 0x12345678


def test_keeloq_is_deterministic():
    key = 0x0123456789ABCDEF
    assert keeloq.encrypt(0xCAFEBABE, key) == keeloq.encrypt(0xCAFEBABE, key)


# --- XTEA ----------------------------------------------------------------------


def test_xtea_round_trip():
    key = (0x4A434915, 0xD6743C2B, 0x1F29D308, 0xE6B79A64)  # ProtoPirate's BF1 schedule
    for v0, v1 in ((0, 0), (0x11223344, 0x55667788), (0xFFFFFFFF, 0x00000000)):
        c0, c1 = xtea.encrypt_block(v0, v1, key)
        assert xtea.decrypt_block(c0, c1, key) == (v0, v1)


def test_xtea_encrypt_changes_the_block():
    key = (0x4039C240, 0xEDA92CAB, 0x4306C02A, 0x02192A04)  # ProtoPirate's BF2 schedule
    assert xtea.encrypt_block(0x11223344, 0x55667788, key) != (0x11223344, 0x55667788)


# --- AUT64 -----------------------------------------------------------------


def _no_zero_nibble_key() -> aut64.Aut64Key:
    # AUT64's offset table has exactly one degenerate (all-zero) row, hit
    # only when a key nibble is literally 0 (table_sub[0] == 0) -- a quirk of
    # the algorithm itself (same "should never happen" comment in the C
    # original), not specific to this port. Real keystore-derived keys are
    # assumed not to hit it; test fixtures avoid the zero nibble so the
    # round-trip property holds.
    return aut64.Aut64Key(
        index=0,
        key=(1, 2, 3, 4, 5, 6, 7, 8),
        pbox=(0, 1, 2, 3, 4, 5, 6, 7),
        sbox=(0, 1, 9, 0xE, 0xD, 0xB, 7, 6, 0xF, 2, 0xC, 5, 0xA, 4, 3, 8),
    )


def test_aut64_round_trip():
    key = _no_zero_nibble_key()
    message = bytes(range(8))
    assert aut64.decrypt(key, aut64.encrypt(key, message)) == message


def test_aut64_round_trip_with_a_shuffled_pbox():
    key = aut64.Aut64Key(
        index=1,
        key=(1, 2, 3, 4, 5, 6, 7, 8),
        pbox=(3, 1, 4, 0, 7, 5, 2, 6),
        sbox=(0xF, 0xE, 0xD, 0xC, 0xB, 0xA, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
    )
    message = bytes([0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x02, 0x03, 0x04])
    assert aut64.decrypt(key, aut64.encrypt(key, message)) == message


def test_aut64_encrypt_changes_the_block():
    key = _no_zero_nibble_key()
    message = bytes(range(8))
    assert aut64.encrypt(key, message) != message


# --- AES-128 -------------------------------------------------------------------


def test_aes128_fips197_known_vector():
    """FIPS-197 Appendix B/C.1 published test vector."""
    key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plaintext = bytes.fromhex("00112233445566778899aabbccddeeff")
    ciphertext = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
    assert aes128.encrypt_block(key, plaintext) == ciphertext
    assert aes128.decrypt_block(key, ciphertext) == plaintext


def test_aes128_round_trip_with_an_arbitrary_key():
    key = bytes(range(16))
    plaintext = bytes(reversed(range(16)))
    assert aes128.decrypt_block(key, aes128.encrypt_block(key, plaintext)) == plaintext


# --- HITAG2 ----------------------------------------------------------------


def test_hitag2_authenticator_is_deterministic():
    key = bytes.fromhex("0123456789AB")
    auth1 = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0x3FF, key=key, epoch=42)
    auth2 = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0x3FF, key=key, epoch=42)
    assert auth1 == auth2
    assert 0 <= auth1 <= 0xFFFFFFFF


def test_hitag2_authenticator_changes_with_the_epoch():
    key = bytes.fromhex("0123456789AB")
    a = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0x3FF, key=key, epoch=1)
    b = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0x3FF, key=key, epoch=2)
    assert a != b


def test_hitag2_authenticator_changes_with_the_key():
    a = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0, key=bytes(6), epoch=1)
    b = hitag2.generate_authenticator(uid=0xDEADBEEF, button=1, control=0, key=bytes.fromhex("0123456789AB"), epoch=1)
    assert a != b
