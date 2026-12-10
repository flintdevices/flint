"""Kia V7 round-trip tests (issue #266, ProtoPirate port)."""
from tools.rf.subghz_protocols.kia_v7 import decode_kia_v7, encode_with_key_kia_v7


def test_decode_rejects_empty_and_garbage_data():
    assert decode_kia_v7("") is None
    assert decode_kia_v7("1 2 3") is None
    assert decode_kia_v7("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in ([90, -90] * 50))
    assert decode_kia_v7(noise) is None


def test_round_trips_serial_button_and_counter():
    serial = (0x112233).to_bytes(4, "big")
    data = encode_with_key_kia_v7(serial, counter=0xAABB, bits=64, te=0)
    assert data is not None

    decoded = decode_kia_v7(data)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V7"
    assert decoded["manufacturer"] == "Kia"
    assert decoded["serial"] == 0x112233
    assert decoded["button"] == 1
    assert decoded["button_name"] == "Lock"
    assert decoded["counter"] == 0xAABB


def test_round_trips_many_counters_and_serials():
    for serial_int in (0x0000000, 0x0000001, 0x0FFFFFF, 0x0ABCDEF):
        for counter in (0, 1, 255, 4095, 0xFFFF):
            serial = serial_int.to_bytes(4, "big")
            data = encode_with_key_kia_v7(serial, counter=counter, bits=64, te=0)
            decoded = decode_kia_v7(data)
            assert decoded is not None, f"serial={serial_int:#x} counter={counter} failed to decode"
            assert decoded["serial"] == serial_int
            assert decoded["counter"] == counter & 0xFFFF


def test_bad_bit_count_rejected():
    serial = (0x112233).to_bytes(4, "big")
    assert encode_with_key_kia_v7(serial, counter=0, bits=63, te=0) is None
    assert encode_with_key_kia_v7(serial, counter=0, bits=65, te=0) is None


def test_short_key_rejected():
    assert encode_with_key_kia_v7(b"\x01\x02", counter=0, bits=64, te=0) is None


def test_truncated_frame_rejected():
    serial = (0x112233).to_bytes(4, "big")
    data = encode_with_key_kia_v7(serial, counter=7, bits=64, te=0)
    assert data is not None
    parts = data.split()
    truncated = " ".join(parts[: len(parts) // 3])
    assert decode_kia_v7(truncated) is None


def test_noise_before_signal_is_skipped():
    serial = (0x112233).to_bytes(4, "big")
    data = encode_with_key_kia_v7(serial, counter=7, bits=64, te=0)
    assert data is not None
    noisy = "90 -90 90 -90 " + data
    decoded = decode_kia_v7(noisy)
    assert decoded is not None
    assert decoded["protocol"] == "Kia V7"
