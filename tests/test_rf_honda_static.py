"""Honda Static round-trip tests (issue #270, ProtoPirate port)."""
from tools.rf.subghz_protocols.honda_static import decode_honda_static, encode_with_key_honda_static


def test_decode_rejects_empty_and_garbage_data():
    assert decode_honda_static("") is None
    assert decode_honda_static("1 2 3") is None
    assert decode_honda_static("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([45, -45] * 80))
    assert decode_honda_static(noise) is None


def test_round_trips_serial_button_and_counter():
    serial = (0x0112233).to_bytes(4, "big")
    data = encode_with_key_honda_static(serial, counter=0xAABB, bits=64, te=0)
    assert data is not None

    decoded = decode_honda_static(data)
    assert decoded is not None
    assert decoded["protocol"] == "Honda Static"
    assert decoded["manufacturer"] == "Honda"
    assert decoded["serial"] == 0x0112233
    assert decoded["button"] == 1
    assert decoded["button_name"] == "Lock"
    assert decoded["counter"] == 0xAABB
    assert decoded["encrypted"] is False


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x0000001, 0x0FFFFFE, 0x0112233, 0x0ABCDEF):
        for counter in (0, 1, 255, 4095, 0xFFFFFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_honda_static(serial, counter=counter, bits=64, te=0)
            decoded = decode_honda_static(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int
            assert decoded["counter"] == counter & 0xFFFFFF


def test_bad_bit_count_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    assert encode_with_key_honda_static(serial, counter=0, bits=63, te=0) is None
    assert encode_with_key_honda_static(serial, counter=0, bits=65, te=0) is None


def test_short_key_rejected():
    assert encode_with_key_honda_static(b"\x01\x02", counter=0, bits=64, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x0112233).to_bytes(4, "big")
    data = encode_with_key_honda_static(serial, counter=7, bits=64, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_honda_static(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x0112233).to_bytes(4, "big")
    data = encode_with_key_honda_static(serial, counter=7, bits=64, te=0)
    assert data is not None
    noisy = "45 -45 45 -45 " + data
    decoded = decode_honda_static(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Honda Static"
