"""Honda V1 round-trip tests (issue #248, ProtoPirate port)."""
from tools.rf.subghz_protocols.honda_v1 import decode_honda_v1, encode_with_key_honda_v1


def test_decode_rejects_empty_and_garbage_data():
    assert decode_honda_v1("") is None
    assert decode_honda_v1("1 2 3") is None
    assert decode_honda_v1("not durations") is None


def test_round_trips_a_serial_and_counter():
    serial = (0x0112233).to_bytes(4, "big")
    data = encode_with_key_honda_v1(serial, counter=42, bits=68, te=0)
    assert data is not None

    decoded = decode_honda_v1(data)
    assert decoded is not None
    assert decoded["protocol"] == "Honda V1"
    assert decoded["serial"] == 0x0112233
    assert decoded["counter"] == 42
    assert decoded["button"] == 8
    assert decoded["encrypted"] is False
    assert decoded["bit_len"] == 68
    assert decoded["crc_ok"] is True


def test_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x0000000, 0),
        (0x0FFFFFF, 0xFFFF),
        (0x0DEADBE, 1),
        (0x0C0FFEE, 0x1234),
        (0x0010203, 0x7FFF),
    ]:
        serial = serial_int.to_bytes(4, "big")
        data = encode_with_key_honda_v1(serial, counter=counter, bits=68, te=0)
        decoded = decode_honda_v1(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed"
        assert decoded["serial"] == serial_int
        assert decoded["counter"] == counter


def test_encode_rejects_an_unsupported_bit_count():
    assert encode_with_key_honda_v1(b"\x00\x00\x00\x01", counter=0, bits=64, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x0010203).to_bytes(4, "big")
    data = encode_with_key_honda_v1(serial, counter=1, bits=68, te=0)
    assert data is not None
    noisy = "1500 -1500 " + data
    decoded = decode_honda_v1(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x0010203


def test_decode_rejects_a_truncated_frame():
    serial = (0x0010203).to_bytes(4, "big")
    data = encode_with_key_honda_v1(serial, counter=1, bits=68, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-20])
    assert decode_honda_v1(truncated) is None
