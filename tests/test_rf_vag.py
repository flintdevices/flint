"""VAG round-trip tests (issue #253, ProtoPirate port)."""
from tools.rf.subghz_protocols.vag import (
    aut64_decrypt,
    aut64_encrypt,
    decode_vag,
    encode_with_key_vag,
    tea_decrypt,
    tea_encrypt,
    unpack_aut64_key,
)

# A valid AUT64 key in the firmware's packed format (16 bytes): byte 0 is an
# ignored index; bytes 1-4 pack the 8 key-nibbles; bytes 5-7 pack the 8-entry
# pbox (3 bits each); bytes 8-15 pack the 16-entry sbox (4 bits each).
# key-nibbles = 1,2,3,4,5,6,7,8 ; pbox = a rotate-by-one permutation of 0-7 ;
# sbox = aut64.c's own table_sub (already a valid permutation of 0-15, so
# it's a convenient stand-in for a real per-vehicle sbox in tests).
_TEST_PBOX = (1, 0, 3, 2, 5, 4, 7, 6)
_TEST_SBOX = (0x0, 0x1, 0x9, 0xE, 0xD, 0xB, 0x7, 0x6, 0xF, 0x2, 0xC, 0x5, 0xA, 0x4, 0x3, 0x8)
_TEST_KEY_NIBBLES = (1, 2, 3, 4, 5, 6, 7, 8)


def _pack_test_aut64_key() -> bytes:
    packed = bytearray(16)
    packed[0] = 0
    for i in range(4):
        packed[i + 1] = (_TEST_KEY_NIBBLES[i * 2] << 4) | _TEST_KEY_NIBBLES[i * 2 + 1]
    pbox_bits = 0
    for v in _TEST_PBOX:
        pbox_bits = (pbox_bits << 3) | v
    packed[5] = (pbox_bits >> 16) & 0xFF
    packed[6] = (pbox_bits >> 8) & 0xFF
    packed[7] = pbox_bits & 0xFF
    for i in range(8):
        packed[i + 8] = (_TEST_SBOX[i * 2] << 4) | _TEST_SBOX[i * 2 + 1]
    return bytes(packed)


_AUT64_PACKED_KEY = _pack_test_aut64_key()


def test_unpack_aut64_key_round_trips_the_packed_fields():
    key_nibbles, pbox, sbox = unpack_aut64_key(_AUT64_PACKED_KEY)
    assert key_nibbles == _TEST_KEY_NIBBLES
    assert pbox == _TEST_PBOX
    assert sbox == _TEST_SBOX


def test_aut64_decrypt_inverts_encrypt_across_a_spread_of_blocks():
    key = unpack_aut64_key(_AUT64_PACKED_KEY)
    for block_int in (0x0000000000000000, 0xFFFFFFFFFFFFFFFF, 0x0123456789ABCDEF, 0xDEADBEEFC0FFEE12):
        block = bytearray(block_int.to_bytes(8, "big"))
        original = bytes(block)
        aut64_encrypt(key, block)
        if block_int != 0:
            # An all-zero block is the one input AUT64 isn't guaranteed to
            # permute away from itself (every substitution/permutation stage
            # here fixes zero); every other spread value must actually change.
            assert bytes(block) != original
        aut64_decrypt(key, block)
        assert bytes(block) == original


def test_tea_decrypt_inverts_encrypt_across_a_spread_of_values():
    for v0, v1 in [(0x00000000, 0x00000000), (0xFFFFFFFF, 0xFFFFFFFF), (0x12345678, 0x9ABCDEF0), (0xDEADBEEF, 0xC0FFEE12)]:
        e0, e1 = tea_encrypt(v0, v1)
        d0, d1 = tea_decrypt(e0, e1)
        assert (d0, d1) == (v0, v1)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_vag("") is None
    assert decode_vag("1 2 3") is None
    assert decode_vag("not durations") is None


def test_type2_round_trips_serial_counter_and_button_with_no_key_material():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_vag(serial, counter=42, bits=80, te=0)
    assert data is not None

    decoded = decode_vag(data)
    assert decoded is not None
    assert decoded["protocol"] == "VAG"
    assert decoded["vag_type"] == 2
    assert decoded["encrypted"] is False
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 42
    assert decoded["button"] == 2
    assert decoded["button_name"] == "Lock"
    assert decoded["bit_len"] == 80


def test_type2_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x00000000, 0),
        (0xFFFFFFFF, 0xFFFFFF),
        (0xDEADBEEF, 1),
        (0xC0FFEE12, 0x1234),
        (0x01020304, 0x7FFFFF),
    ]:
        serial = serial_int.to_bytes(4, "big")
        data = encode_with_key_vag(serial, counter=counter, bits=80, te=0)
        assert data is not None
        decoded = decode_vag(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed"
        assert decoded["serial"] == serial_int
        assert decoded["counter"] == (counter & 0xFFFFFF)


def test_type3_reports_encrypted_with_no_aut64_key_available_to_decode():
    serial = (0x55667788).to_bytes(4, "big")
    data = encode_with_key_vag(serial + _AUT64_PACKED_KEY, counter=7, bits=80, te=0)
    assert data is not None

    decoded = decode_vag(data)
    assert decoded is not None
    assert decoded["protocol"] == "VAG"
    assert decoded["vag_type"] == 3
    assert decoded["encrypted"] is True
    # decode_vag() never receives the AUT64 key, so the block that carries
    # serial/counter stays unrecovered -- same shape as star_line's
    # unknown-manufacturer-key case.
    assert decoded["serial"] is None
    assert decoded["counter"] is None
    assert decoded["button"] == 2
    assert decoded["button_name"] == "Lock"
    assert isinstance(decoded["block"], bytes)
    assert len(decoded["block"]) == 8


def test_block_decrypts_back_to_the_original_counter_given_the_aut64_key():
    serial = (0xAABBCCDD).to_bytes(4, "big")
    aut_key = unpack_aut64_key(_AUT64_PACKED_KEY)
    data = encode_with_key_vag(serial + _AUT64_PACKED_KEY, counter=0x4321, bits=80, te=0)
    decoded = decode_vag(data)
    assert decoded is not None

    block = bytearray(decoded["block"])
    aut64_decrypt(aut_key, block)
    serial_out = int.from_bytes(block[0:4], "big")
    counter_out = block[4] | (block[5] << 8) | (block[6] << 16)
    btn_out = (block[7] >> 4) & 0xF
    assert serial_out == 0xAABBCCDD
    assert counter_out == 0x4321
    assert btn_out == 2


def test_encode_rejects_an_unsupported_bit_count():
    serial = (0x00000001).to_bytes(4, "big")
    assert encode_with_key_vag(serial, counter=0, bits=57, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_serial():
    assert encode_with_key_vag(b"\x00\x01", counter=0, bits=80, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x0A0B0C0D).to_bytes(4, "big")
    data = encode_with_key_vag(serial, counter=1, bits=80, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_vag(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x0A0B0C0D


def test_decode_rejects_a_truncated_frame():
    serial = (0x0A0B0C0D).to_bytes(4, "big")
    data = encode_with_key_vag(serial, counter=1, bits=80, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-20])
    assert decode_vag(truncated) is None
