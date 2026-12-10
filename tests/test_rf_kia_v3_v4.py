"""Kia V3/V4 (KeeLoq) round-trip tests (issue #263, ProtoPirate port)."""
from tools.rf.crypto.keeloq import decrypt as keeloq_decrypt
from tools.rf.subghz_protocols.kia_v3_v4 import (
    decode_kia_v3_v4,
    encode_with_key_kia_v3,
    encode_with_key_kia_v4,
)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_kia_v3_v4("") is None
    assert decode_kia_v3_v4("1 2 3") is None
    assert decode_kia_v3_v4("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([100, -100] * 20))
    assert decode_kia_v3_v4(noise) is None


def test_v4_round_trips_cleartext_serial_and_button():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v4(serial + manufacturer_key, counter=42, bits=68, te=0)
    assert data is not None

    decoded = decode_kia_v3_v4(data)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V4"
    assert decoded["manufacturer"] == "Kia"
    assert decoded["serial"] == 0x0112233
    assert decoded["button"] == 1
    assert decoded["bit_len"] == 68
    assert decoded["encrypted"] is True
    assert decoded["counter"] is None


def test_v3_round_trips_cleartext_serial_and_button():
    serial = (0x0ABCDEF).to_bytes(4, "big")
    manufacturer_key = (0xA5A5A5A5A5A5A5A5).to_bytes(8, "big")
    data = encode_with_key_kia_v3(serial + manufacturer_key, counter=7, bits=68, te=0)
    assert data is not None

    decoded = decode_kia_v3_v4(data)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V3"
    assert decoded["button"] == 1
    assert decoded["encrypted"] is True
    assert decoded["counter"] is None


def test_hop_decrypts_back_to_the_original_counter_given_the_manufacturer_key():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    counter = 0x1234
    data = encode_with_key_kia_v4(serial + manufacturer_key, counter=counter, bits=68, te=0)
    decoded = decode_kia_v3_v4(data)
    assert decoded is not None

    decrypted = keeloq_decrypt(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
    dec_button = (decrypted >> 28) & 0x0F
    dec_serial_lsb = (decrypted >> 16) & 0xFF
    dec_counter = decrypted & 0xFFFF

    assert dec_button == 1
    assert dec_serial_lsb == decoded["serial"] & 0xFF
    assert dec_counter == counter


def test_hop_decrypts_back_for_v3_too():
    serial = (0x0ABCDEF).to_bytes(4, "big")
    manufacturer_key = (0xDEADBEEFDEADBEEF).to_bytes(8, "big")
    counter = 0x0ABC
    data = encode_with_key_kia_v3(serial + manufacturer_key, counter=counter, bits=68, te=0)
    decoded = decode_kia_v3_v4(data)
    assert decoded is not None

    decrypted = keeloq_decrypt(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
    dec_button = (decrypted >> 28) & 0x0F
    dec_serial_lsb = (decrypted >> 16) & 0xFF
    dec_counter = decrypted & 0xFFFF

    assert dec_button == 1
    assert dec_serial_lsb == decoded["serial"] & 0xFF
    assert dec_counter == counter


def test_round_trips_many_counters_and_serials():
    manufacturer_key = (0x1122334455667788).to_bytes(8, "big")
    for serial_int in (0x0000000, 0x0000001, 0x0FFFFFF, 0x0ABCDEF):
        for counter in (0, 1, 255, 4095, 0xFFFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_kia_v4(serial + manufacturer_key, counter=counter, bits=68, te=0)
            decoded = decode_kia_v3_v4(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"

            decrypted = keeloq_decrypt(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
            assert decrypted & 0xFFFF == counter & 0xFFFF


def test_bad_bit_count_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    key = serial + manufacturer_key
    assert encode_with_key_kia_v4(key, counter=0, bits=67, te=0) is None
    assert encode_with_key_kia_v4(key, counter=0, bits=69, te=0) is None


def test_missing_manufacturer_key_bytes_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    assert encode_with_key_kia_v4(serial, counter=0, bits=68, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v4(serial + manufacturer_key, counter=7, bits=68, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v3_v4(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v4(serial + manufacturer_key, counter=7, bits=68, te=0)
    assert data is not None
    noisy = "100 -100 100 -100 " + data
    decoded = decode_kia_v3_v4(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V4"
