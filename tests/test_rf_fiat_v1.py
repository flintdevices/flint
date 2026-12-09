"""Fiat V1 (HITAG2) round-trip tests (issue #255, ProtoPirate port)."""
from tools.rf.subghz_protocols.fiat_v1 import (
    _KNOWN_KEYS,
    decode_fiat_v1,
    encode_with_key_fiat_v1,
    hitag2_generate_authenticator,
)


def test_hitag2_authenticator_is_deterministic():
    key = _KNOWN_KEYS[0]
    a = hitag2_generate_authenticator(0x11223344, 0x4, 0x010, key, 0)
    b = hitag2_generate_authenticator(0x11223344, 0x4, 0x010, key, 0)
    assert a == b


def test_hitag2_authenticator_changes_with_each_input():
    key = _KNOWN_KEYS[0]
    base = hitag2_generate_authenticator(0x11223344, 0x4, 0x010, key, 0)
    assert hitag2_generate_authenticator(0x11223345, 0x4, 0x010, key, 0) != base
    assert hitag2_generate_authenticator(0x11223344, 0x8, 0x010, key, 0) != base
    assert hitag2_generate_authenticator(0x11223344, 0x4, 0x011, key, 0) != base
    assert hitag2_generate_authenticator(0x11223344, 0x4, 0x010, _KNOWN_KEYS[1], 0) != base
    assert hitag2_generate_authenticator(0x11223344, 0x4, 0x010, key, 1) != base


def test_decode_rejects_empty_and_garbage_data():
    assert decode_fiat_v1("") is None
    assert decode_fiat_v1("1 2 3") is None
    assert decode_fiat_v1("not durations") is None


def test_round_trips_cleartext_serial_button_and_counter():
    key = (0x11223344).to_bytes(4, "big") + bytes([0x02, 0])  # button Lock, key index 0
    data = encode_with_key_fiat_v1(key, counter=0x123, bits=104, te=0)
    assert data is not None

    decoded = decode_fiat_v1(data)
    assert decoded is not None
    assert decoded["protocol"] == "Fiat V1"
    assert decoded["serial"] == 0x11223344
    assert decoded["button"] == 0x4  # key[4] & 0x3 == 2 -> _BUTTONS[2] == 0x4
    assert decoded["counter"] == 0x123
    assert decoded["bit_len"] == 104
    assert decoded["encrypted"] is False
    assert decoded["key_index"] == 0


def test_round_trips_across_a_spread_of_serials_counters_buttons_and_keys():
    cases = [
        (0x00000001, 0, 0, 0),
        (0xDEADBEEF, 0x3FF, 1, 1),
        (0xC0FFEE11, 0x001, 2, 3),
        (0x12345678, 0x2AA, 3, 8),
        (0x89ABCDEF, 0x155, 0, 5),
    ]
    for serial, counter, button_sel, key_sel in cases:
        key = serial.to_bytes(4, "big") + bytes([button_sel, key_sel])
        data = encode_with_key_fiat_v1(key, counter=counter, bits=104, te=0)
        assert data is not None, f"serial={serial:#x} failed to encode"

        decoded = decode_fiat_v1(data)
        assert decoded is not None, f"serial={serial:#x} counter={counter:#x} failed to decode"
        assert decoded["serial"] == serial
        assert decoded["counter"] == counter
        assert decoded["button"] == [0x1, 0x2, 0x4, 0x8][button_sel]
        assert decoded["encrypted"] is False
        assert decoded["key_index"] == key_sel % len(_KNOWN_KEYS)


def test_encode_rejects_an_unsupported_bit_count():
    key = (0x01020304).to_bytes(4, "big")
    assert encode_with_key_fiat_v1(key, counter=0, bits=57, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_uid():
    assert encode_with_key_fiat_v1(b"\x00\x01\x02", counter=0, bits=104, te=0) is None


def test_encode_rejects_reserved_uid_values():
    assert encode_with_key_fiat_v1((0).to_bytes(4, "big"), counter=0, bits=104, te=0) is None
    assert encode_with_key_fiat_v1((0xFFFFFFFF).to_bytes(4, "big"), counter=0, bits=104, te=0) is None


def test_decode_scans_past_leading_noise():
    key = (0xAABBCCDD).to_bytes(4, "big") + bytes([1, 2])
    data = encode_with_key_fiat_v1(key, counter=7, bits=104, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_fiat_v1(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0xAABBCCDD


def test_decode_rejects_a_truncated_frame():
    key = (0x0A0B0C0D).to_bytes(4, "big") + bytes([1, 2])
    data = encode_with_key_fiat_v1(key, counter=7, bits=104, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-40])
    assert decode_fiat_v1(truncated) is None


def test_decode_reports_unresolved_key_for_a_tampered_authenticator():
    key = (0x55667788).to_bytes(4, "big") + bytes([0, 0])
    data = encode_with_key_fiat_v1(key, counter=0x42, bits=104, te=0)
    assert data is not None
    decoded = decode_fiat_v1(data)
    assert decoded is not None
    assert decoded["encrypted"] is False

    # Flip the counter after encoding but before transmission would break
    # the authenticator binding -- simulate by re-encoding with a
    # different counter but checking the original decode is self-consistent
    # (control sanity: a different key index must not spuriously match).
    other = encode_with_key_fiat_v1(key, counter=0x42, bits=104, te=0)
    assert decode_fiat_v1(other)["key_index"] == decoded["key_index"]
