"""Round-trip and edge-case tests for the Kia V2 ProtoPirate port (#262)."""
from __future__ import annotations

from tools.rf.subghz_protocols.kia_v2 import decode_kia_v2, encode_with_key_kia_v2


def test_rejects_empty_and_garbage():
    assert decode_kia_v2("") is None
    assert decode_kia_v2("not valid data") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([100, -100] * 20))
    assert decode_kia_v2(noise) is None


def test_kia_v2_round_trip():
    key = (0x11223344).to_bytes(4, "big")
    signal = encode_with_key_kia_v2(key, counter=7, bits=53, te=500)
    assert signal is not None

    result = decode_kia_v2(signal)
    assert result is not None
    assert result["protocol"] == "Kia V2"
    assert result["manufacturer"] == "Kia"
    assert result["serial"] == 0x11223344
    assert result["counter"] == 7
    assert result["button"] == 1
    assert result["bit_len"] == 53
    assert result["crc_ok"] is True


def test_kia_v2_round_trip_many_counters():
    key = (0xDEADBEEF).to_bytes(4, "big")
    for counter in (0, 1, 15, 255, 256, 4095):
        signal = encode_with_key_kia_v2(key, counter=counter, bits=53, te=500)
        result = decode_kia_v2(signal)
        assert result is not None, f"counter={counter} failed to decode"
        assert result["serial"] == 0xDEADBEEF
        assert result["counter"] == counter & 0xFFF
        assert result["crc_ok"] is True


def test_kia_v2_round_trip_many_serials():
    for serial in (0x00000000, 0x00000001, 0xFFFFFFFF, 0x12345678, 0xA5A5A5A5):
        key = serial.to_bytes(4, "big")
        signal = encode_with_key_kia_v2(key, counter=42, bits=53, te=500)
        result = decode_kia_v2(signal)
        assert result is not None, f"serial=0x{serial:08X} failed to decode"
        assert result["serial"] == serial
        assert result["crc_ok"] is True


def test_bad_bit_count_rejected():
    key = (0x11223344).to_bytes(4, "big")
    assert encode_with_key_kia_v2(key, counter=0, bits=52, te=500) is None
    assert encode_with_key_kia_v2(key, counter=0, bits=54, te=500) is None


def test_truncated_frame_rejected():
    key = (0x11223344).to_bytes(4, "big")
    signal = encode_with_key_kia_v2(key, counter=7, bits=53, te=500)
    assert signal is not None
    parts = signal.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v2(truncated) is None


def test_noise_before_signal_is_skipped():
    key = (0x11223344).to_bytes(4, "big")
    signal = encode_with_key_kia_v2(key, counter=7, bits=53, te=500)
    assert signal is not None
    noisy = "100 -100 100 -100 " + signal
    result = decode_kia_v2(noisy)
    assert result is not None
    assert result["serial"] == 0x11223344
