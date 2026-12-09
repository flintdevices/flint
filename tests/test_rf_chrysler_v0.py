"""Chrysler V0 round-trip tests (issue #246, ProtoPirate port)."""
from tools.rf.subghz_protocols.chrysler_v0 import (
    decode_chrysler_v0,
    encode_with_key_chrysler_v0,
)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_chrysler_v0("") is None
    assert decode_chrysler_v0("1 2 3") is None
    assert decode_chrysler_v0("not durations") is None


def test_round_trips_with_an_even_seed():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_chrysler_v0(serial, counter=4, bits=80, te=0)
    assert data is not None

    decoded = decode_chrysler_v0(data)
    assert decoded is not None
    assert decoded["protocol"] == "Chrysler V0"
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 4
    assert decoded["button"] == 1
    assert decoded["encrypted"] is False
    assert decoded["bit_len"] == 80


def test_round_trips_with_an_odd_seed():
    serial = (0xDEADBEEF).to_bytes(4, "big")
    data = encode_with_key_chrysler_v0(serial, counter=7, bits=80, te=0)
    assert data is not None

    decoded = decode_chrysler_v0(data)
    assert decoded is not None
    assert decoded["serial"] == 0xDEADBEEF
    assert decoded["counter"] == 7


def test_round_trips_across_every_seed_value():
    serial = (0xC0FFEE42).to_bytes(4, "big")
    for seed in range(64):
        data = encode_with_key_chrysler_v0(serial, counter=seed, bits=80, te=0)
        decoded = decode_chrysler_v0(data)
        assert decoded is not None, f"seed {seed} failed to decode"
        assert decoded["serial"] == 0xC0FFEE42
        assert decoded["counter"] == seed


def test_encode_rejects_an_unsupported_bit_count():
    assert encode_with_key_chrysler_v0(b"\x00\x00\x00\x01", counter=0, bits=64, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x01020304).to_bytes(4, "big")
    data = encode_with_key_chrysler_v0(serial, counter=1, bits=80, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_chrysler_v0(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x01020304


def test_decode_rejects_a_truncated_frame():
    serial = (0x01020304).to_bytes(4, "big")
    data = encode_with_key_chrysler_v0(serial, counter=1, bits=80, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-10])
    assert decode_chrysler_v0(truncated) is None
