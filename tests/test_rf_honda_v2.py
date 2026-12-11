"""Honda V2 round-trip tests (issue #271, ProtoPirate port)."""
from tools.rf.subghz_protocols.honda_v2 import decode_honda_v2, encode_with_key_honda_v2


def test_decode_rejects_empty_and_garbage_data():
    assert decode_honda_v2("") is None
    assert decode_honda_v2("1 2 3") is None
    assert decode_honda_v2("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([250, -250] * 100))
    assert decode_honda_v2(noise) is None


def test_round_trips_serial_button_and_counter():
    serial = (0x112233).to_bytes(3, "big")
    data = encode_with_key_honda_v2(serial, counter=0x1AB, bits=81, te=0)
    assert data is not None

    decoded = decode_honda_v2(data)
    assert decoded is not None
    assert decoded["protocol"] == "Honda V2"
    assert decoded["manufacturer"] == "Honda"
    assert decoded["serial"] == 0x112233
    assert decoded["button"] == 0x04
    assert decoded["button_name"] == "Unlock"
    assert decoded["counter"] == 0x1AB
    assert decoded["encrypted"] is False


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x000000, 0x000001, 0xFFFFFF, 0x112233, 0xABCDEF):
        for counter in (0, 1, 63, 255, 0x1FF):
            serial = serial_int.to_bytes(3, "big")
            data = encode_with_key_honda_v2(serial, counter=counter, bits=81, te=0)
            decoded = decode_honda_v2(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int
            assert decoded["counter"] == counter & 0x1FF


def test_bad_bit_count_rejected():
    serial = (0x112233).to_bytes(3, "big")
    assert encode_with_key_honda_v2(serial, counter=0, bits=80, te=0) is None
    assert encode_with_key_honda_v2(serial, counter=0, bits=82, te=0) is None


def test_short_key_rejected():
    assert encode_with_key_honda_v2(b"\x01\x02", counter=0, bits=81, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x112233).to_bytes(3, "big")
    data = encode_with_key_honda_v2(serial, counter=7, bits=81, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_honda_v2(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x112233).to_bytes(3, "big")
    data = encode_with_key_honda_v2(serial, counter=7, bits=81, te=0)
    assert data is not None
    noisy = "90 -90 90 -90 " + data
    decoded = decode_honda_v2(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Honda V2"
