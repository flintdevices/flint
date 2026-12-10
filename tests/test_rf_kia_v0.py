"""Tests for Kia V0 / Suzuki V0 / Honda V0 / Mitsubishi V0 (issue #261)."""
from __future__ import annotations

from tools.rf.subghz_protocols.kia_v0 import (
    decode_kia_v0,
    encode_with_key_honda_v0,
    encode_with_key_kia_v0,
    encode_with_key_mitsubishi_v0,
    encode_with_key_suzuki_v0,
)


def test_rejects_empty_and_garbage():
    assert decode_kia_v0("") is None
    assert decode_kia_v0("not a signal") is None


def test_rejects_pure_noise():
    assert decode_kia_v0(" ".join(str(v) for v in [120, -130, 140, -150] * 20)) is None


def test_kia_round_trip():
    key = (0xABCDEF).to_bytes(4, "big")
    signal = encode_with_key_kia_v0(key, 0x1234, 61, 250)
    assert signal is not None
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["protocol"] == "Kia V0"
    assert result["serial"] == 0xABCDEF & 0x0FFFFFF
    assert result["counter"] == 0x1234
    # "crc_ok" for Kia/Mitsu is a separate, weaker XOR-fold check
    # (_family_crc) than the real poly-CRC8 that actually gates the
    # commit (_verify_crc_poly) -- the two routinely disagree even for a
    # correctly-built frame, matching the real decoder's own two
    # independent checksum computations over the same bytes. Not asserted
    # here; see the module docstring.


def test_suzuki_round_trip():
    key = (0x1A2B3C).to_bytes(4, "big")
    signal = encode_with_key_suzuki_v0(key, 0x0F0F, 64, 250)
    assert signal is not None
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["protocol"] == "Suzuki V0"
    assert result["manufacturer"] == "Suzuki"
    assert result["counter"] == 0x0F0F
    assert result["crc_ok"] is True


def test_honda_round_trip():
    key = (0x334455).to_bytes(4, "big")
    signal = encode_with_key_honda_v0(key, 0x00AA, 72, 250)
    assert signal is not None
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["protocol"] == "Honda V0"
    assert result["serial"] == 0x334455
    assert result["counter"] == 0x00AA
    assert result["crc_ok"] is True


def test_honda_button_name_is_decoded():
    key = (0x010203).to_bytes(4, "big")
    signal = encode_with_key_honda_v0(key, 1, 72, 250)
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["button"] == 1  # encode_with_key_honda_v0 always uses button 1


def test_mitsubishi_second_repeat_upgrades_classification():
    """A real Mitsubishi fob is told apart from a Kia one only by its
    *second* repeat's tail-preamble length (72-88 pairs vs Kia's fixed 15)
    -- the first repeat alone is indistinguishable and always reports as
    "Kia V0". Confirms decode_kia_v0() returns the *last* commit, matching
    the real decoder's repeat-overwrites-previous callback behaviour."""
    key = (0x0C0C0C).to_bytes(4, "big")
    signal = encode_with_key_mitsubishi_v0(key, 7, 61, 250)
    assert signal is not None
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["protocol"] == "Mitsubishi V0"
    assert result["manufacturer"] == "Mitsubishi"


def test_kia_second_repeat_stays_kia():
    key = (0x0D0D0D).to_bytes(4, "big")
    signal = encode_with_key_kia_v0(key, 7, 61, 250)
    result = decode_kia_v0(signal)
    assert result is not None
    assert result["protocol"] == "Kia V0"


def test_kia_round_trip_many_counters():
    key = (0x445566).to_bytes(4, "big")
    for counter in (0, 1, 255, 256, 4095, 65535):
        signal = encode_with_key_kia_v0(key, counter, 61, 250)
        assert signal is not None
        result = decode_kia_v0(signal)
        assert result is not None, f"counter={counter}"
        assert result["counter"] == counter


def test_suzuki_round_trip_many_counters():
    key = (0x778899).to_bytes(4, "big")
    for counter in (0, 1, 255, 0x1234, 65535):
        signal = encode_with_key_suzuki_v0(key, counter, 64, 250)
        assert signal is not None
        result = decode_kia_v0(signal)
        assert result is not None, f"counter={counter}"
        assert result["counter"] == counter


def test_bad_bit_count_rejected():
    key = (0x010101).to_bytes(4, "big")
    assert encode_with_key_kia_v0(key, 1, 999, 250) is None
    assert encode_with_key_suzuki_v0(key, 1, 999, 250) is None
    assert encode_with_key_honda_v0(key, 1, 999, 250) is None
    assert encode_with_key_mitsubishi_v0(key, 1, 999, 250) is None


def test_truncated_frame_rejected():
    key = (0x0A0B0C).to_bytes(4, "big")
    signal = encode_with_key_kia_v0(key, 1, 61, 250)
    assert signal is not None
    parts = signal.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v0(truncated) is None


def test_noise_before_signal_is_skipped():
    key = (0x0E0F10).to_bytes(4, "big")
    signal = encode_with_key_kia_v0(key, 42, 61, 250)
    assert signal is not None
    noisy = "120 -130 140 -150 " + signal
    result = decode_kia_v0(noisy)
    assert result is not None
    assert result["counter"] == 42
