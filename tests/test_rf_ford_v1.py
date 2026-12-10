"""Ford V1 round-trip tests (issue #267, ProtoPirate port)."""
from tools.rf.subghz_protocols.ford_v1 import decode_ford_v1, encode_with_key_ford_v1


def test_decode_rejects_empty_and_garbage_data():
    assert decode_ford_v1("") is None
    assert decode_ford_v1("1 2 3") is None
    assert decode_ford_v1("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([45, -45] * 50))
    assert decode_ford_v1(noise) is None


def test_round_trips_serial_button_and_counter():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v1(serial, counter=0xABCDE, bits=136, te=0)
    assert data is not None

    decoded = decode_ford_v1(data)
    assert decoded is not None
    assert decoded["protocol"] == "Ford V1"
    assert decoded["manufacturer"] == "Ford"
    assert decoded["serial"] == 0x11223344
    assert decoded["button"] == 1
    assert decoded["button_name"] == "Lock"
    assert decoded["counter"] == 0xABCDE
    assert decoded["encryption_supported"] is True


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x00000000, 0x00000001, 0xFFFFFFFF, 0x11223344, 0xABCDEF01, 0xDEADBEEF):
        for counter in (0, 1, 255, 0xFFFF, 0xFFFFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_ford_v1(serial, counter=counter, bits=136, te=0)
            decoded = decode_ford_v1(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int
            assert decoded["counter"] == counter & 0xFFFFF
            assert decoded["encryption_supported"] is True


def test_bad_bit_count_rejected():
    serial = (0x11223344).to_bytes(4, "big")
    assert encode_with_key_ford_v1(serial, counter=0, bits=135, te=0) is None
    assert encode_with_key_ford_v1(serial, counter=0, bits=137, te=0) is None


def test_short_key_rejected():
    assert encode_with_key_ford_v1(b"\x01\x02", counter=0, bits=136, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v1(serial, counter=7, bits=136, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_ford_v1(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x11223344).to_bytes(4, "big")
    data = encode_with_key_ford_v1(serial, counter=7, bits=136, te=0)
    assert data is not None
    noisy = "45 -45 45 -45 " + data
    decoded = decode_ford_v1(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Ford V1"
