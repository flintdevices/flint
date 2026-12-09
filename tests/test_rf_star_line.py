"""StarLine (KeeLoq) round-trip tests (issue #252, ProtoPirate port)."""
from tools.rf.subghz_protocols.star_line import (
    decode_star_line,
    encode_with_key_star_line,
    keeloq_decrypt,
    keeloq_encrypt,
)


def test_keeloq_decrypt_inverts_encrypt_across_a_spread_of_values():
    for data, key in [
        (0x00000000, 0x0000000000000000),
        (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF),
        (0x12345678, 0x0123456789ABCDEF),
        (0xDEADBEEF, 0xA5A5A5A5A5A5A5A5),
        (0x01020304, 0x1122334455667788),
    ]:
        assert keeloq_decrypt(keeloq_encrypt(data, key), key) == data


def test_decode_rejects_empty_and_garbage_data():
    assert decode_star_line("") is None
    assert decode_star_line("1 2 3") is None
    assert decode_star_line("not durations") is None


def test_round_trips_cleartext_serial_and_button():
    serial = (0x112233).to_bytes(3, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_star_line(serial + manufacturer_key, counter=42, bits=64, te=0)
    assert data is not None

    decoded = decode_star_line(data)
    assert decoded is not None
    assert decoded["protocol"] == "StarLine"
    assert decoded["serial"] == 0x112233
    assert decoded["button"] == 1
    assert decoded["bit_len"] == 64
    assert decoded["encrypted"] is True
    # The hop (and therefore the counter) needs the manufacturer key from
    # a keystore flint doesn't ship -- decode_star_line never recovers it.
    assert decoded["counter"] is None


def test_hop_decrypts_back_to_the_original_counter_given_the_manufacturer_key():
    serial = (0xABCDEF).to_bytes(3, "big")
    manufacturer_key = (0xA5A5A5A5A5A5A5A5).to_bytes(8, "big")
    data = encode_with_key_star_line(serial + manufacturer_key, counter=0x1234, bits=64, te=0)
    decoded = decode_star_line(data)
    assert decoded is not None

    decrypt = keeloq_decrypt(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
    button = decrypt >> 24
    end_serial = (decrypt >> 16) & 0xFF
    counter = decrypt & 0xFFFF
    assert button == 1
    assert end_serial == 0xEF  # low byte of the serial
    assert counter == 0x1234


def test_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x000000, 0),
        (0xFFFFFF, 0xFFFF),
        (0xDEADBE, 1),
        (0xC0FFEE, 0x1234),
        (0x010203, 0x7FFF),
    ]:
        serial = serial_int.to_bytes(3, "big")
        manufacturer_key = (0x1122334455667788).to_bytes(8, "big")
        data = encode_with_key_star_line(serial + manufacturer_key, counter=counter, bits=64, te=0)
        decoded = decode_star_line(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed"
        assert decoded["serial"] == serial_int


def test_encode_rejects_an_unsupported_bit_count():
    serial = (0x000001).to_bytes(3, "big")
    manufacturer_key = (0x00).to_bytes(8, "big")
    assert encode_with_key_star_line(serial + manufacturer_key, counter=0, bits=57, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_manufacturer_key():
    assert encode_with_key_star_line(b"\x00" * 8, counter=0, bits=64, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x010203).to_bytes(3, "big")
    manufacturer_key = (0x99).to_bytes(8, "big")
    data = encode_with_key_star_line(serial + manufacturer_key, counter=1, bits=64, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_star_line(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x010203


def test_decode_rejects_a_truncated_frame():
    serial = (0x010203).to_bytes(3, "big")
    manufacturer_key = (0x99).to_bytes(8, "big")
    data = encode_with_key_star_line(serial + manufacturer_key, counter=1, bits=64, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-20])
    assert decode_star_line(truncated) is None
