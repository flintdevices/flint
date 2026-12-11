"""Kia V6 AES-128 round-trip tests (issue #265, ProtoPirate port)."""
from tools.rf.subghz_protocols.kia_v6 import (
    decode_kia_v6,
    decrypt_kia_v6,
    encode_with_key_kia_v6,
)

_SERIAL = (0x112233).to_bytes(3, "big")
_KEYSTORE_A = (0x0123456789ABCDEF).to_bytes(8, "big")
_KEYSTORE_B = (0xFEDCBA9876543210).to_bytes(8, "big")
_KEY = _SERIAL + _KEYSTORE_A + _KEYSTORE_B


def test_decode_rejects_empty_and_garbage_data():
    assert decode_kia_v6("") is None
    assert decode_kia_v6("1 2 3") is None
    assert decode_kia_v6("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([80, -80] * 50))
    assert decode_kia_v6(noise) is None


def test_round_trips_fx_field():
    data = encode_with_key_kia_v6(_KEY, counter=0x1234, bits=144, te=0)
    assert data is not None

    decoded = decode_kia_v6(data)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V6"
    assert decoded["manufacturer"] == "Kia"
    assert decoded["fx"] == 0
    assert decoded["encrypted"] is True
    assert decoded["counter"] is None


def test_hop_decrypts_back_to_the_original_fields_given_the_keystore():
    counter = 0xAABBCCDD
    data = encode_with_key_kia_v6(_KEY, counter=counter, bits=144, te=0)
    decoded = decode_kia_v6(data)
    assert decoded is not None

    recovered = decrypt_kia_v6(
        decoded["hop"], int.from_bytes(_KEYSTORE_A, "big"), int.from_bytes(_KEYSTORE_B, "big")
    )
    assert recovered["crc_ok"] is True
    assert recovered["serial"] == 0x112233
    assert recovered["button"] == 1
    assert recovered["counter"] == counter


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x000000, 0x000001, 0xFFFFFF, 0xABCDEF):
        for counter in (0, 1, 255, 0xFFFF, 0xFFFFFFFF):
            serial = serial_int.to_bytes(3, "big")
            key = serial + _KEYSTORE_A + _KEYSTORE_B
            data = encode_with_key_kia_v6(key, counter=counter, bits=144, te=0)
            decoded = decode_kia_v6(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"

            recovered = decrypt_kia_v6(
                decoded["hop"],
                int.from_bytes(_KEYSTORE_A, "big"),
                int.from_bytes(_KEYSTORE_B, "big"),
            )
            assert recovered["crc_ok"] is True
            assert recovered["serial"] == serial_int
            assert recovered["counter"] == counter & 0xFFFFFFFF


def test_bad_bit_count_rejected():
    assert encode_with_key_kia_v6(_KEY, counter=0, bits=143, te=0) is None
    assert encode_with_key_kia_v6(_KEY, counter=0, bits=145, te=0) is None


def test_missing_keystore_bytes_rejected():
    assert encode_with_key_kia_v6(_SERIAL + _KEYSTORE_A, counter=0, bits=144, te=0) is None


def test_truncated_frame_rejected():
    data = encode_with_key_kia_v6(_KEY, counter=7, bits=144, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v6(truncated) is None


def test_noise_before_signal_is_skipped():
    data = encode_with_key_kia_v6(_KEY, counter=7, bits=144, te=0)
    assert data is not None
    noisy = "80 -80 80 -80 " + data
    decoded = decode_kia_v6(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V6"
