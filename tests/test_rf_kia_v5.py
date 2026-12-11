"""Kia V5 round-trip tests (issue #264, ProtoPirate port)."""
from tools.rf.subghz_protocols.kia_v5 import (
    decode_kia_v5,
    encode_with_key_kia_v5,
    mixer_decode,
)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_kia_v5("") is None
    assert decode_kia_v5("1 2 3") is None
    assert decode_kia_v5("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([100, -100] * 20))
    assert decode_kia_v5(noise) is None


def test_round_trips_cleartext_serial_and_button():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v5(serial + manufacturer_key, counter=42, bits=64, te=0)
    assert data is not None

    decoded = decode_kia_v5(data)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V5"
    assert decoded["manufacturer"] == "Kia"
    assert decoded["serial"] == 0x0112233
    assert decoded["button"] == 1
    assert decoded["encrypted"] is True
    assert decoded["counter"] is None


def test_hop_decrypts_back_to_the_original_counter_given_the_manufacturer_key():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    counter = 0x1234
    data = encode_with_key_kia_v5(serial + manufacturer_key, counter=counter, bits=64, te=0)
    decoded = decode_kia_v5(data)
    assert decoded is not None

    recovered_counter = mixer_decode(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
    assert recovered_counter == counter


def test_round_trips_many_counters_and_serials():
    manufacturer_key = (0x1122334455667788).to_bytes(8, "big")
    for serial_int in (0x0000000, 0x0000001, 0x0FFFFFF, 0x0ABCDEF):
        for counter in (0, 1, 255, 4095, 0xFFFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_kia_v5(serial + manufacturer_key, counter=counter, bits=64, te=0)
            decoded = decode_kia_v5(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int

            recovered = mixer_decode(decoded["hop"], int.from_bytes(manufacturer_key, "big"))
            assert recovered == counter & 0xFFFF


def test_bad_bit_count_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    key = serial + manufacturer_key
    assert encode_with_key_kia_v5(key, counter=0, bits=63, te=0) is None
    assert encode_with_key_kia_v5(key, counter=0, bits=65, te=0) is None


def test_missing_manufacturer_key_bytes_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    assert encode_with_key_kia_v5(serial, counter=0, bits=64, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v5(serial + manufacturer_key, counter=7, bits=64, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v5(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x0112233).to_bytes(4, "big")
    manufacturer_key = (0x0123456789ABCDEF).to_bytes(8, "big")
    data = encode_with_key_kia_v5(serial + manufacturer_key, counter=7, bits=64, te=0)
    assert data is not None
    noisy = "100 -100 100 -100 " + data
    decoded = decode_kia_v5(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V5"
