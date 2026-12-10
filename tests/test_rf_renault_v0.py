"""Renault V0 (replay-class, decode + encode) tests (issue #260,
ProtoPirate port).

Not every (serial, button, counter) triple is achievable (see the
module's own docstring): the 24 parity bits only encode
button/counter, while the accept checksum XORs in the whole frame
including serial. `_valid_serial_for` derives, for a given
button/counter, a serial whose `byte0^byte1^byte2` lands on the one
value the rest of the frame needs -- with byte0 forced to 0 so the
frame's MSB (serial's own top bit) stays 0 and avoids the genuine
upstream preamble-counting ambiguity documented in the module (a
leading-1 data bit gets silently absorbed into the preamble count).
"""
from tools.rf.subghz_protocols.renault_v0 import (
    _build_key,
    _type13_valid,
    _u64_to_bytes_be,
    decode_renault_v0,
    encode_with_key_renault_v0,
)


def _valid_serial_for(button: int, counter: int) -> int:
    data0, key2 = _build_key(0, button, counter)
    bytes0 = list(_u64_to_bytes_be(data0))
    fixed_rest = (
        bytes0[3] ^ bytes0[4] ^ bytes0[5] ^ bytes0[6] ^ bytes0[7]
        ^ ((key2 >> 10) & 0xFF) ^ ((key2 >> 2) & 0xFF)
    )
    required_checksum = ((key2 & 3) << 6) | 0x13
    s = required_checksum ^ fixed_rest
    serial = s << 8  # byte0=0 (keeps data's MSB clear), byte1=s, byte2=0
    data, key2b = _build_key(serial, button, counter)
    assert _type13_valid(data, key2b)
    return serial


def _key_for(serial: int, button: int) -> bytes:
    return bytes([(serial >> 16) & 0xFF, (serial >> 8) & 0xFF, serial & 0xFF, button])


def test_decode_rejects_empty_and_garbage_data():
    assert decode_renault_v0("") is None
    assert decode_renault_v0("1 2 3") is None
    assert decode_renault_v0("not durations") is None


def test_decode_rejects_pure_noise():
    noise = " ".join(str(v) for v in [150, -200, 250, -300, 90, -90] * 20)
    assert decode_renault_v0(noise) is None


def test_round_trip_unlock():
    button, counter = 0x0A, 42
    serial = _valid_serial_for(button, counter)
    sig = encode_with_key_renault_v0(_key_for(serial, button), counter, 0x52, 0)
    assert sig is not None
    decoded = decode_renault_v0(sig)
    assert decoded is not None
    assert decoded["protocol"] == "Renault V0"
    assert decoded["serial"] == serial
    assert decoded["button"] == button
    assert decoded["button_name"] == "Unlock"
    assert decoded["counter"] == counter
    assert decoded["bit_len"] == 0x52
    assert decoded["encrypted"] is False


def test_round_trip_lock_and_trunk():
    for button, expected_name in ((0x06, "Lock"), (0x05, "Trunk")):
        counter = 7
        serial = _valid_serial_for(button, counter)
        sig = encode_with_key_renault_v0(_key_for(serial, button), counter, 0x52, 0)
        assert sig is not None
        decoded = decode_renault_v0(sig)
        assert decoded is not None
        assert decoded["button_name"] == expected_name
        assert decoded["serial"] == serial
        assert decoded["counter"] == counter


def test_round_trip_many_counters():
    button = 0x0A
    for counter in (0, 1, 63, 64, 65, 127, 128, 200, 255):
        serial = _valid_serial_for(button, counter)
        sig = encode_with_key_renault_v0(_key_for(serial, button), counter, 0x52, 0)
        assert sig is not None
        decoded = decode_renault_v0(sig)
        assert decoded is not None
        assert decoded["counter"] == counter
        assert decoded["serial"] == serial


def test_encode_rejects_an_invalid_button():
    assert encode_with_key_renault_v0(bytes([1, 2, 3, 0x07]), 5, 0x52, 0) is None


def test_encode_rejects_an_unachievable_combination():
    # serial=0 essentially never satisfies the byte-XOR checksum constraint
    # for an arbitrary counter (see module docstring); this one is known bad.
    assert encode_with_key_renault_v0(bytes([0, 0, 0, 0x0A]), 1, 0x52, 0) is None


def test_encode_rejects_a_bad_bit_count():
    serial = _valid_serial_for(0x0A, 1)
    assert encode_with_key_renault_v0(_key_for(serial, 0x0A), 1, 99, 0) is None


def test_encode_rejects_a_short_key():
    assert encode_with_key_renault_v0(bytes([1, 2, 3]), 1, 0x52, 0) is None


def test_decode_scans_past_leading_noise():
    button, counter = 0x0A, 9
    serial = _valid_serial_for(button, counter)
    sig = encode_with_key_renault_v0(_key_for(serial, button), counter, 0x52, 0)
    noisy = "150 -150 " + sig
    decoded = decode_renault_v0(noisy)
    assert decoded is not None
    assert decoded["serial"] == serial


def test_decode_rejects_a_truncated_frame():
    button, counter = 0x0A, 9
    serial = _valid_serial_for(button, counter)
    sig = encode_with_key_renault_v0(_key_for(serial, button), counter, 0x52, 0)
    parts = sig.split(" ")
    truncated = " ".join(parts[: len(parts) // 4])
    assert decode_renault_v0(truncated) is None


def test_decode_rejects_a_frame_with_an_invalid_button_field():
    # A hand-built frame whose button field (bits 39:32) isn't one of
    # Trunk/Lock/Unlock must be rejected even if everything else about the
    # bit stream otherwise looks plausible.
    button, counter = 0x0A, 1
    serial = _valid_serial_for(button, counter)
    data, key2 = _build_key(serial, button, counter)
    # corrupt the button field in `data` without touching anything else,
    # so the checksum (which no longer matches) correctly rejects it.
    bad_data = data ^ (0x01 << 32)
    from tools.rf.subghz_protocols.renault_v0 import _emit_bit, _get_bit_msb82, _merge_adjacent

    edges = []
    edges.append((True, 1000))
    state = 1
    for _ in range(16):
        state = _emit_bit(edges, state, True)
    for bit_index in range(0x52):
        bit = _get_bit_msb82(bad_data, key2, bit_index)
        state = _emit_bit(edges, state, bit)
    if state == 2:
        edges.append((True, 0x7D))
    edges.append((False, 250))
    merged = _merge_adjacent(edges)
    sig = " ".join(str(d if lvl else -d) for lvl, d in merged)
    assert decode_renault_v0(sig) is None
