"""Ford V0 round-trip tests (issue #247, ProtoPirate port)."""
from tools.rf.subghz_protocols.ford_v0 import decode_ford_v0, encode_with_key_ford_v0


def test_decode_rejects_empty_and_garbage_data():
    assert decode_ford_v0("") is None
    assert decode_ford_v0("1 2 3") is None
    assert decode_ford_v0("not durations") is None


def test_round_trips_a_serial_and_counter():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v0(serial, counter=42, bits=64, te=0)
    assert data is not None

    decoded = decode_ford_v0(data)
    assert decoded is not None
    assert decoded["protocol"] == "Ford V0"
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 42
    assert decoded["button"] == 2
    assert decoded["encrypted"] is False
    assert decoded["bit_len"] == 64
    assert decoded["crc_ok"] is True


def test_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x00000000, 0),
        (0xFFFFFFFF, 0x7FFFF),
        (0xDEADBEEF, 1),
        (0xC0FFEE42, 0x12345),
        (0x01020304, 0x3FFFF),
    ]:
        serial = serial_int.to_bytes(4, "big")
        data = encode_with_key_ford_v0(serial, counter=counter, bits=64, te=0)
        decoded = decode_ford_v0(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed"
        assert decoded["serial"] == serial_int
        assert decoded["counter"] == counter


def test_encode_rejects_an_unsupported_bit_count():
    assert encode_with_key_ford_v0(b"\x00\x00\x00\x01", counter=0, bits=80, te=0) is None


def test_encode_masks_the_counter_to_19_bits():
    serial = (0x01020304).to_bytes(4, "big")
    data = encode_with_key_ford_v0(serial, counter=0x90000, bits=64, te=0)
    decoded = decode_ford_v0(data)
    assert decoded is not None
    assert decoded["counter"] == 0x90000 & 0x7FFFF


def test_decode_scans_past_leading_noise():
    serial = (0x01020304).to_bytes(4, "big")
    data = encode_with_key_ford_v0(serial, counter=1, bits=64, te=0)
    assert data is not None
    noisy = "900 -900 " + data
    decoded = decode_ford_v0(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x01020304


def test_decode_rejects_a_truncated_frame():
    serial = (0x01020304).to_bytes(4, "big")
    data = encode_with_key_ford_v0(serial, counter=1, bits=64, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-10])
    assert decode_ford_v0(truncated) is None
