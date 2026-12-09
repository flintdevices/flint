"""Subaru round-trip tests (issue #251, ProtoPirate port)."""
from tools.rf.subghz_protocols.subaru import decode_subaru, encode_with_key_subaru


def test_decode_rejects_empty_and_garbage_data():
    assert decode_subaru("") is None
    assert decode_subaru("1 2 3") is None
    assert decode_subaru("not durations") is None


def test_round_trips_a_serial_and_counter():
    serial = (0x112233).to_bytes(4, "big")
    data = encode_with_key_subaru(serial, counter=42, bits=64, te=0)
    assert data is not None

    decoded = decode_subaru(data)
    assert decoded is not None
    assert decoded["protocol"] == "Subaru"
    assert decoded["serial"] == 0x112233
    assert decoded["counter"] == 42
    assert decoded["button"] == 1
    assert decoded["encrypted"] is False
    assert decoded["bit_len"] == 64
    # crc_ok mirrors the real firmware's internal validity check, which
    # authenticates a genuine fob's serial against its own rotation-based
    # encoding -- it's informational only (never gates the callback), and
    # an arbitrary synthetic serial has no reason to satisfy it.
    assert decoded["crc_ok"] is False


def test_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x000000, 0),
        (0xFFFFFF, 0xFFFF),
        (0xDEADBE, 1),
        (0xC0FFEE, 0x1234),
        (0x010203, 0x7FFF),
    ]:
        serial = serial_int.to_bytes(4, "big")
        data = encode_with_key_subaru(serial, counter=counter, bits=64, te=0)
        decoded = decode_subaru(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed"
        assert decoded["serial"] == serial_int
        assert decoded["counter"] == counter


def test_encode_rejects_an_unsupported_bit_count():
    assert encode_with_key_subaru(b"\x00\x00\x00\x01", counter=0, bits=57, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x010203).to_bytes(4, "big")
    data = encode_with_key_subaru(serial, counter=1, bits=64, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_subaru(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x010203


def test_decode_rejects_a_truncated_frame():
    serial = (0x010203).to_bytes(4, "big")
    data = encode_with_key_subaru(serial, counter=1, bits=64, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-20])
    assert decode_subaru(truncated) is None
