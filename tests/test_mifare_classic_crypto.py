"""flint/hal/_mifare_classic.py: Crypto1 cipher ported from Momentum's
crypto1.c, CRC_A, and the raw-bit-with-parity packing used by RealNfcHAL's
MIFARE Classic auth/read path. No hardware, no mock HAL."""
import pytest

from flint.hal._mifare_classic import (
    Crypto1, _filter, crc_a, crypto1_bit, crypto1_byte, crypto1_init, crypto1_word,
    decrypt_bytes, encrypt_plain_frame, encrypt_reader_nonce,
    pack_bits_with_parity, sector_count, sector_first_block, sector_for_block,
    sector_trailer_block, unpack_data_bytes,
)


def _tag_side_decrypt_data_coupled(cipher: Crypto1, ciphertext: bytes) -> bytes:
    """Only used by this test file: a real MIFARE Classic chip decrypts NR
    bit by bit, re-feeding each recovered plaintext bit straight back into
    its own LFSR (crypto1_bit's `in` argument) as it goes -- that data
    coupling is what keeps the tag's cipher in lockstep with the reader's
    `c` in encrypt_reader_nonce() for a correct key, and is exactly why a
    wrong key desyncs the two silently instead of raising. flint itself
    never needs this (it only ever plays the reader side, which already
    knows its own `nr` in plaintext), but the test needs an independent
    way to confirm encrypt_reader_nonce() against the tag's side of the
    protocol instead of just calling the same production function twice."""
    out = bytearray(len(ciphertext))
    for i, enc_byte in enumerate(ciphertext):
        plain_byte = 0
        for bitpos in range(8):
            ks_bit = _filter(cipher.odd)
            plain_bit = ((enc_byte >> bitpos) & 1) ^ ks_bit
            crypto1_bit(cipher, plain_bit, False)
            plain_byte |= plain_bit << bitpos
        out[i] = plain_byte
    return bytes(out)


def test_crc_a_of_halt_command():
    # HALT (0x50 0x00) is the one CRC_A value easy to confirm independently:
    # ISO14443-3 documents it as 0x50 0x00 0x57 0xCD.
    assert crc_a(bytes([0x50, 0x00])) == bytes([0x57, 0xCD])


def test_crc_a_of_empty_is_the_init_value():
    assert crc_a(b"") == bytes([0x63, 0x63])


def test_crypto1_keystream_is_deterministic_for_same_key_and_seed():
    key = int.from_bytes(bytes.fromhex("FFFFFFFFFFFF"), "big")
    c1, c2 = Crypto1(), Crypto1()
    crypto1_init(c1, key)
    crypto1_init(c2, key)
    crypto1_word(c1, 0x12345678, False)
    crypto1_word(c2, 0x12345678, False)
    assert c1 == c2
    assert crypto1_byte(c1, 0, False) == crypto1_byte(c2, 0, False)


def test_crypto1_different_keys_diverge():
    key_a = int.from_bytes(bytes.fromhex("FFFFFFFFFFFF"), "big")
    key_b = int.from_bytes(bytes.fromhex("A0A1A2A3A4A5"), "big")
    c1, c2 = Crypto1(), Crypto1()
    crypto1_init(c1, key_a)
    crypto1_init(c2, key_b)
    crypto1_word(c1, 0x12345678, False)
    crypto1_word(c2, 0x12345678, False)
    assert c1 != c2


def test_encrypt_reader_nonce_matches_tag_side_computation_for_correct_key():
    """The reader and a real tag run the identical cipher, seeded the same
    way, so for the correct key the reader's {NR,AR} must decrypt (under an
    independently-seeded second Crypto1 instance -- standing in for the
    tag) back to the exact `nr` the reader chose, and the 4 "AR" bytes must
    equal that same tag-side instance's own encrypted successor-of-NT
    computation. This is the property a real MIFARE Classic chip checks
    internally to accept or reject an auth attempt."""
    key = bytes.fromhex("FFFFFFFFFFFF")
    key_int = int.from_bytes(key, "big")
    cuid = 0xDEADBEEF
    nt = bytes.fromhex("12345678")
    nr = bytes.fromhex("AABBCCDD")

    enc8, parity8, _reader_cipher = encrypt_reader_nonce(key, cuid, nt, nr)
    assert len(enc8) == 8
    assert len(parity8) == 8

    # Tag side: an independent Crypto1 instance seeded the same way.
    tag_cipher = Crypto1()
    crypto1_init(tag_cipher, key_int)
    nt_num = int.from_bytes(nt, "big")
    crypto1_word(tag_cipher, nt_num ^ cuid, False)
    recovered_nr = _tag_side_decrypt_data_coupled(tag_cipher, enc8[:4])
    assert recovered_nr == nr

    from flint.hal._mifare_classic import crypto1_prng_successor
    expected_nt = crypto1_prng_successor(nt_num, 32)
    expected_ar = bytearray(4)
    for i in range(4):
        expected_nt = crypto1_prng_successor(expected_nt, 8)
        expected_ar[i] = crypto1_byte(tag_cipher, 0, False) ^ (expected_nt & 0xFF)
    assert bytes(expected_ar) == enc8[4:]


def test_encrypt_reader_nonce_wrong_key_does_not_recover_nr():
    nt = bytes.fromhex("12345678")
    nr = bytes.fromhex("AABBCCDD")
    cuid = 0xDEADBEEF
    enc8, _parity8, _c = encrypt_reader_nonce(bytes.fromhex("FFFFFFFFFFFF"), cuid, nt, nr)

    wrong_key_int = int.from_bytes(bytes.fromhex("A0A1A2A3A4A5"), "big")
    tag_cipher = Crypto1()
    crypto1_init(tag_cipher, wrong_key_int)
    nt_num = int.from_bytes(nt, "big")
    crypto1_word(tag_cipher, nt_num ^ cuid, False)
    recovered_nr = _tag_side_decrypt_data_coupled(tag_cipher, enc8[:4])
    assert recovered_nr != nr


def test_encrypt_plain_frame_round_trips_with_decrypt_bytes():
    """Session continuation: the same running cipher state encrypts a
    command and later decrypts its response, exactly as one
    mifare_classic_read_block() call does."""
    key = bytes.fromhex("A0A1A2A3A4A5")
    cuid = 0x11223344
    nt = bytes.fromhex("8899AABB")
    nr = bytes.fromhex("00112233")
    _enc8, _parity8, cipher = encrypt_reader_nonce(key, cuid, nt, nr)

    plain_cmd = bytes([0x30, 4]) + crc_a(bytes([0x30, 4]))
    ciphertext, parity = encrypt_plain_frame(cipher, plain_cmd)
    assert len(ciphertext) == 4
    assert len(parity) == 4

    # A second cipher, independently re-derived the same way (standing in
    # for the tag continuing its own copy of the same keystream), decrypts
    # it back to the original command.
    tag_cipher = Crypto1()
    crypto1_init(tag_cipher, int.from_bytes(key, "big"))
    nt_num = int.from_bytes(nt, "big")
    crypto1_word(tag_cipher, nt_num ^ cuid, False)
    crypto1_byte(tag_cipher, nr[0], False)
    crypto1_byte(tag_cipher, nr[1], False)
    crypto1_byte(tag_cipher, nr[2], False)
    crypto1_byte(tag_cipher, nr[3], False)
    from flint.hal._mifare_classic import crypto1_prng_successor
    nt_succ = crypto1_prng_successor(nt_num, 32)
    for _ in range(4):
        nt_succ = crypto1_prng_successor(nt_succ, 8)
        crypto1_byte(tag_cipher, 0, False)
    recovered = decrypt_bytes(tag_cipher, ciphertext)
    assert recovered == plain_cmd


def test_pack_bits_with_parity_round_trips_full_bytes():
    data = bytes([0xAA, 0x55, 0x00, 0xFF])
    parity = [True, False, True, False]
    fifo, full_bytes, trailing_bits = pack_bits_with_parity(data, parity)
    assert full_bytes == 4  # 4 bytes * 9 bits = 36 bits = 4 bytes + 4 bits
    assert trailing_bits == 4
    assert len(fifo) == 5
    recovered = unpack_data_bytes(fifo, 4)
    assert bytes(recovered) == data


def test_pack_bits_with_parity_exact_byte_boundary():
    # 8 bytes * 9 bits = 72 bits = exactly 9 bytes, no trailing bits.
    data = bytes(range(8))
    parity = [bool(i % 2) for i in range(8)]
    fifo, full_bytes, trailing_bits = pack_bits_with_parity(data, parity)
    assert full_bytes == 9
    assert trailing_bits == 0
    assert len(fifo) == 9
    assert unpack_data_bytes(fifo, 8) == list(data)


def test_unpack_data_bytes_returns_fewer_bytes_when_input_is_short():
    # 1 FIFO byte = 8 bits: enough for byte 0's 8 data bits (its trailing
    # parity bit, and everything after, is simply absent) but not for a
    # second byte's 9-bit group.
    assert unpack_data_bytes([0xFF], 4) == [0xFF]
    assert unpack_data_bytes([], 4) == []


@pytest.mark.parametrize("key_type", ["A", "B"])
def test_encrypt_reader_nonce_accepts_both_key_types_identically(key_type):
    # key_type only changes which AUTH command byte RealNfcHAL sends
    # (0x60/0x61) -- the cipher math itself does not depend on it.
    key = bytes.fromhex("FFFFFFFFFFFF")
    enc8, parity8, _c = encrypt_reader_nonce(key, 1, bytes(4), bytes(4))
    assert len(enc8) == 8 and len(parity8) == 8


def test_sector_layout_1k():
    assert sector_count(64) == 16
    assert sector_for_block(0, 64) == 0
    assert sector_for_block(3, 64) == 0
    assert sector_for_block(4, 64) == 1
    assert sector_for_block(63, 64) == 15
    assert sector_first_block(15, 64) == 60
    assert sector_trailer_block(0, 64) == 3
    assert sector_trailer_block(15, 64) == 63


def test_sector_layout_mini():
    assert sector_count(20) == 5
    assert sector_trailer_block(4, 20) == 19


def test_sector_layout_4k_mixed_sector_sizes():
    assert sector_count(256) == 40
    # First 32 sectors: 4 blocks each (blocks 0-127).
    assert sector_for_block(127, 256) == 31
    assert sector_trailer_block(31, 256) == 127
    # Last 8 sectors: 16 blocks each (blocks 128-255).
    assert sector_for_block(128, 256) == 32
    assert sector_first_block(32, 256) == 128
    assert sector_trailer_block(32, 256) == 143
    assert sector_for_block(255, 256) == 39
    assert sector_trailer_block(39, 256) == 255
