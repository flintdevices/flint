"""Fiat V0 (static-emu, no cipher) round-trip tests (issue #257,
ProtoPirate port). See tools/rf/subghz_protocols/fiat_v0.py's module
docstring for why encode_with_key_fiat_v0 is not a literal
transliteration of fiat_v0.c's own (self-inconsistent) encoder.
"""
from tools.rf.subghz_protocols.fiat_v0 import decode_fiat_v0, encode_with_key_fiat_v0

_SERIAL_BYTES = (0x11223344).to_bytes(4, "big")


def test_decode_rejects_empty_and_garbage_data():
    assert decode_fiat_v0("") is None
    assert decode_fiat_v0("1 2 3") is None
    assert decode_fiat_v0("not durations") is None


def test_decode_rejects_pure_noise():
    noise = " ".join(str(v) for v in [300, -400, 500, -600, 125, -125] * 20)
    assert decode_fiat_v0(noise) is None


def test_round_trips_serial_counter_and_button():
    key = _SERIAL_BYTES + bytes([0x08])
    data = encode_with_key_fiat_v0(key, counter=0x05060708, bits=71, te=0)
    assert data is not None

    decoded = decode_fiat_v0(data)
    assert decoded is not None
    assert decoded["protocol"] == "Fiat V0"
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 0x05060708
    assert decoded["button"] == 0x08
    assert decoded["button_name"] == "Unlock"
    assert decoded["bit_len"] == 71
    assert decoded["encrypted"] is False


def test_round_trips_across_a_spread_of_serials_counters_and_buttons():
    cases = [
        (0x00000000, 0x00000000, 0x04),  # Lock
        (0xDEADBEEF, 0x12345678, 0x08),  # Unlock
        (0xFFFFFFFF, 0xFFFFFFFF, 0x0B),  # Unlock, all-ones edge case
        (0x80000000, 0x80000000, 0x05),  # MSB set in both fields
        (0x7F7F7F7F, 0x00000001, 0x3F),  # non-button endbyte -> "??"
    ]
    for serial, counter, button in cases:
        key = serial.to_bytes(4, "big") + bytes([button])
        data = encode_with_key_fiat_v0(key, counter=counter, bits=71, te=0)
        assert data is not None, f"serial={serial:#x} failed to encode"

        decoded = decode_fiat_v0(data)
        assert decoded is not None, f"serial={serial:#x} counter={counter:#x} failed to decode"
        assert decoded["serial"] == serial
        assert decoded["counter"] == counter
        assert decoded["button"] == button & 0x3F


def test_encode_defaults_button_to_unlock_when_key_has_no_fifth_byte():
    data = encode_with_key_fiat_v0(_SERIAL_BYTES, counter=1, bits=71, te=0)
    assert data is not None
    decoded = decode_fiat_v0(data)
    assert decoded is not None
    assert decoded["button"] == 0x08
    assert decoded["button_name"] == "Unlock"


def test_encode_rejects_an_unsupported_bit_count():
    assert encode_with_key_fiat_v0(_SERIAL_BYTES, counter=0, bits=64, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_serial():
    assert encode_with_key_fiat_v0(b"\x00\x01\x02", counter=0, bits=71, te=0) is None


def test_decode_scans_past_leading_noise():
    key = _SERIAL_BYTES + bytes([0x04])
    data = encode_with_key_fiat_v0(key, counter=0x42, bits=71, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_fiat_v0(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x11223344


def test_decode_rejects_a_truncated_frame():
    key = _SERIAL_BYTES + bytes([0x08])
    data = encode_with_key_fiat_v0(key, counter=0x42, bits=71, te=0)
    assert data is not None
    parts = data.split(" ")
    # Keep only the preamble plus the start of the first burst's data --
    # not enough edges to ever complete a 71-bit body.
    truncated = " ".join(parts[:2 * 150 + 20])
    assert decode_fiat_v0(truncated) is None


def test_decode_recovers_from_a_corrupted_first_preamble_via_the_second_burst():
    """3-burst encoding; wreck the first burst's preamble so it can never
    reach sync, and confirm the decoder recovers via the second burst's
    own preamble (same multi-burst-redundancy shape other ports rely on).
    There is no checksum in this protocol (see module docstring), so a
    corruption anywhere past sync would just decode to different-but-
    "valid" garbage rather than failing -- this test corrupts the
    preamble itself, the one thing that reliably prevents a frame from
    ever reaching the data phase at all.
    """
    key = _SERIAL_BYTES + bytes([0x08])
    data = encode_with_key_fiat_v0(key, counter=0x99, bits=71, te=0)
    assert data is not None
    parts = [int(p) for p in data.split(" ")]

    # Scramble every pulse of the first burst's preamble (durations
    # outside the te_short tolerance) so FiatV0DecoderStepPreamble can
    # never accumulate 150 pairs for burst 1.
    for i in range(0, 2 * 150):
        parts[i] = 9999 if parts[i] > 0 else -9999
    corrupted = " ".join(str(p) for p in parts)

    decoded = decode_fiat_v0(corrupted)
    assert decoded is not None
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 0x99
