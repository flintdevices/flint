"""Ford V2 round-trip tests (issue #268, ProtoPirate port)."""
from tools.rf.subghz_protocols.ford_v2 import decode_ford_v2, encode_with_key_ford_v2


def test_decode_rejects_empty_and_garbage_data():
    assert decode_ford_v2("") is None
    assert decode_ford_v2("1 2 3") is None
    assert decode_ford_v2("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([90, -90] * 80))
    assert decode_ford_v2(noise) is None


def test_round_trips_serial_button_and_counter():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v2(serial, counter=0xAABB, bits=104, te=0)
    assert data is not None

    decoded = decode_ford_v2(data)
    assert decoded is not None
    assert decoded["protocol"] == "Ford V2"
    assert decoded["manufacturer"] == "Ford"
    assert decoded["serial"] == 0x11223344
    assert decoded["button"] == 0x10
    assert decoded["button_name"] == "Lock"
    assert decoded["counter"] == 0xAABB


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x00000000, 0x00000001, 0xFFFFFFFF, 0x11223344, 0xABCDEF01, 0xDEADBEEF):
        for counter in (0, 1, 255, 0xFFFF, 0x7FFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_ford_v2(serial, counter=counter, bits=104, te=0)
            decoded = decode_ford_v2(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int
            assert decoded["counter"] == counter & 0xFFFF


def test_bad_bit_count_rejected():
    serial = (0x11223344).to_bytes(4, "big")
    assert encode_with_key_ford_v2(serial, counter=0, bits=103, te=0) is None
    assert encode_with_key_ford_v2(serial, counter=0, bits=105, te=0) is None


def test_short_key_rejected():
    assert encode_with_key_ford_v2(b"\x01\x02", counter=0, bits=104, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v2(serial, counter=7, bits=104, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_ford_v2(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v2(serial, counter=7, bits=104, te=0)
    assert data is not None
    noisy = "90 -90 90 -90 " + data
    decoded = decode_ford_v2(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Ford V2"
