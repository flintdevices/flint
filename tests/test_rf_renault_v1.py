"""Renault V1 (HITAG2) round-trip tests (issue #256, ProtoPirate port).

Brute-force test cases are deliberately crafted so the real,
bounded-but-full (`hitag2_brute_force`'s default `_BF_CANDIDATES` =
0x40000) search used by `decode_renault_v1()` finds a match on or near
its very first candidate -- the search breaks out as soon as it finds a
match, so a small matching index keeps these fast regardless of the
nominal 2**18 bound (see renault_v1.py's module docstring). The one
guaranteed-miss case instead calls `hitag2_brute_force()` directly with a
small `max_candidates`, per the port brief's own suggestion, to verify
the miss path for real without paying for a full 262144-candidate sweep.
"""
from tools.rf.subghz_protocols.renault_v1 import (
    _PREAMBLE_PAIRS,
    decode_renault_v1,
    encode_with_key_renault_v1,
    hitag2_brute_force,
    hitag2_build_iv,
    hitag2_clock_cipher,
    hitag2_encrypt_from_iv,
    hitag2_feedback,
    hitag2_filter,
    hitag2_serial_permute,
)

_SERIAL_BE = (0x01020304).to_bytes(4, "big")


def test_hitag2_filter_and_feedback_are_deterministic():
    state = [0x11, 0x22, 0x33, 0x44, 0x55, 0x66]
    assert hitag2_filter(list(state)) == hitag2_filter(list(state))
    assert hitag2_feedback(list(state)) == hitag2_feedback(list(state))


def test_hitag2_serial_permute_changes_with_serial():
    base = hitag2_serial_permute(_SERIAL_BE)
    other = hitag2_serial_permute((0x01020305).to_bytes(4, "big"))
    assert base != other
    assert hitag2_serial_permute(_SERIAL_BE) == base


def test_hitag2_encrypt_from_iv_is_deterministic_and_changes_with_input():
    iv = hitag2_build_iv(5, 1, 0)
    base = bytes(hitag2_encrypt_from_iv(_SERIAL_BE, iv))
    assert bytes(hitag2_encrypt_from_iv(_SERIAL_BE, iv)) == base

    assert bytes(hitag2_encrypt_from_iv(_SERIAL_BE, hitag2_build_iv(6, 1, 0))) != base
    assert bytes(hitag2_encrypt_from_iv(_SERIAL_BE, hitag2_build_iv(5, 2, 0))) != base
    assert bytes(hitag2_encrypt_from_iv(_SERIAL_BE, hitag2_build_iv(5, 1, 1))) != base
    other_serial = (0x05060708).to_bytes(4, "big")
    assert bytes(hitag2_encrypt_from_iv(other_serial, iv)) != base


def test_hitag2_clock_cipher_mutates_in_place_and_is_deterministic():
    state1 = [_SERIAL_BE[0], _SERIAL_BE[1], _SERIAL_BE[2], _SERIAL_BE[3], 0x12, 0x34]
    iv_work1 = [0x01, 0x02, 0x03, 0x04]
    iv_orig1 = [0x05, 0x06, 0x07, 0x08]
    hitag2_clock_cipher(state1, iv_work1, iv_orig1)

    state2 = [_SERIAL_BE[0], _SERIAL_BE[1], _SERIAL_BE[2], _SERIAL_BE[3], 0x12, 0x34]
    iv_work2 = [0x01, 0x02, 0x03, 0x04]
    iv_orig2 = [0x05, 0x06, 0x07, 0x08]
    hitag2_clock_cipher(state2, iv_work2, iv_orig2)

    assert state1 == state2
    assert iv_work1 == iv_work2


def test_decode_rejects_empty_and_garbage_data():
    assert decode_renault_v1("") is None
    assert decode_renault_v1("1 2 3") is None
    assert decode_renault_v1("not durations") is None


def test_decode_rejects_pure_noise():
    noise = " ".join(str(v) for v in [300, -400, 500, -600, 125, -125] * 20)
    assert decode_renault_v1(noise) is None


def test_round_trips_cleartext_serial_button_counter_and_recovers_seed():
    # seed=0 and counter < 1024 drive the brute-force's unknown residual
    # (iv[1]'s top 2 bits, iv[2], iv[3]) to 0, so the real, full-bound
    # search in decode_renault_v1() matches on candidate 0 -- see module
    # docstring and this file's own docstring.
    serial = 0x11223344
    key = serial.to_bytes(4, "big") + bytes([1]) + (0).to_bytes(4, "big")
    data = encode_with_key_renault_v1(key, counter=0x123, bits=104, te=0)
    assert data is not None

    decoded = decode_renault_v1(data)
    assert decoded is not None
    assert decoded["protocol"] == "Renault V1"
    assert decoded["serial"] == serial
    assert decoded["button"] == 2  # _BUTTONS[1 & 0x3] == 2 (Unlock)
    assert decoded["button_name"] == "Unlock"
    assert decoded["counter10"] == 0x123
    assert decoded["counter"] == 0x123
    assert decoded["bit_len"] == 104
    assert decoded["recovered"] == "yes"
    assert decoded["encrypted"] is False
    assert decoded["seed"] is not None


def test_round_trips_across_a_spread_of_serials_counters_and_buttons():
    # Each case keeps seed bits [11:0] and counter bits [11:0] at 0 so the
    # unknown brute-force residual is a small, fast-to-find candidate
    # index (0 or close to it), while still varying serial/button/counter
    # across a real spread.
    cases = [
        (0x00000001, 0x000, 0),
        (0xC0FFEE11, 0x001, 1),
        (0x12345678, 0x002, 2),
        (0x89ABCDEF, 0x003, 3),
        (0x7F7F7F7F, 0x3FF, 0),
    ]
    for serial, counter, button_sel in cases:
        key = serial.to_bytes(4, "big") + bytes([button_sel]) + (0).to_bytes(4, "big")
        data = encode_with_key_renault_v1(key, counter=counter, bits=104, te=0)
        assert data is not None, f"serial={serial:#x} failed to encode"

        decoded = decode_renault_v1(data)
        assert decoded is not None, f"serial={serial:#x} counter={counter:#x} failed to decode"
        assert decoded["serial"] == serial
        assert decoded["counter10"] == counter
        assert decoded["button"] == [1, 2, 4, 8][button_sel]
        assert decoded["recovered"] == "yes"
        assert decoded["counter"] == counter


def test_brute_force_recovers_a_small_nonzero_candidate():
    serial = 0xDEADBEEF
    seed = 0x00000A00  # nonzero but small residual bits -> small cand index
    key = serial.to_bytes(4, "big") + bytes([2]) + seed.to_bytes(4, "big")
    data = encode_with_key_renault_v1(key, counter=0x001, bits=104, te=0)
    assert data is not None

    decoded = decode_renault_v1(data)
    assert decoded is not None
    assert decoded["serial"] == serial
    assert decoded["recovered"] == "yes"
    assert decoded["counter"] == 0x001


def test_hitag2_brute_force_reports_a_miss_within_a_small_bounded_search():
    """Exercises the real miss path directly (not through decode_renault_v1
    -- a guaranteed miss there would mean scanning the full 2**18 default,
    too slow for a test suite), with a seed chosen so the matching
    candidate index is certainly far outside a small bound."""
    serial_be = (0xAABBCCDD).to_bytes(4, "big")
    iv = hitag2_build_iv(cnt=0x1234, btn=1, seed=0xFFFFFFFF)
    raw = hitag2_encrypt_from_iv(serial_be, iv)

    found = hitag2_brute_force(bytes(raw), max_candidates=256)
    assert found is None


def test_hitag2_brute_force_finds_a_crafted_small_candidate_directly():
    serial_be = (0x01020304).to_bytes(4, "big")
    iv = hitag2_build_iv(cnt=0x007, btn=4, seed=0)
    raw = hitag2_encrypt_from_iv(serial_be, iv)

    found = hitag2_brute_force(bytes(raw), max_candidates=256)
    assert found == iv


def test_encode_rejects_an_unsupported_bit_count():
    key = (0x01020304).to_bytes(4, "big")
    assert encode_with_key_renault_v1(key, counter=0, bits=57, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_serial():
    assert encode_with_key_renault_v1(b"\x00\x01\x02", counter=0, bits=104, te=0) is None


def test_decode_scans_past_leading_noise():
    key = (0xAABBCCDD).to_bytes(4, "big") + bytes([1]) + (0).to_bytes(4, "big")
    data = encode_with_key_renault_v1(key, counter=0x010, bits=104, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_renault_v1(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0xAABBCCDD


def test_decode_rejects_a_truncated_frame():
    key = (0x0A0B0C0D).to_bytes(4, "big") + bytes([1]) + (0).to_bytes(4, "big")
    data = encode_with_key_renault_v1(key, counter=0x010, bits=104, te=0)
    assert data is not None
    # Keep only the preamble plus the start of the first long frame -- not
    # enough edges anywhere in the string to complete a single 104-bit
    # body, so no long frame (complete or otherwise) can ever accept.
    parts = data.split(" ")
    truncated = " ".join(parts[: 2 * _PREAMBLE_PAIRS + 40])
    assert decode_renault_v1(truncated) is None


def _build_one_long_frame_signal(header: int, data: int, key_2: int) -> str:
    """A single long frame (preamble + one 104-bit header/data/key_2 body
    + a trailing gap), built from the same primitives
    `encode_with_key_renault_v1` uses, so a test can hand it an
    intentionally-corrupted `key_2` (breaking the XOR checksum) without
    going through the cipher at all."""
    from tools.rf.subghz_protocols.renault_v1 import (
        _add_bits,
        _HEADER_BITS,
        _HEADER_HIGH_US,
        _HEADER_LOW_US,
        _KEY2_BITS,
        _KEY_BITS,
        _merge_adjacent,
        _PREAMBLE_PAIRS,
        _TE_US,
    )

    edges: list[tuple[bool, int]] = []
    for _ in range(_PREAMBLE_PAIRS):
        edges.append((True, _TE_US))
        edges.append((False, _TE_US))
    edges.append((False, _HEADER_LOW_US))
    edges.append((True, _HEADER_HIGH_US))
    _add_bits(edges, header, _HEADER_BITS)
    _add_bits(edges, data, _KEY_BITS)
    _add_bits(edges, key_2, _KEY2_BITS)
    edges.append((False, 5000))

    merged = _merge_adjacent(edges)
    return " ".join(str(duration if level else -duration) for level, duration in merged)


def test_decode_rejects_a_frame_with_a_tampered_checksum():
    """The XOR checksum (raw[10]) is a hard gate here, unlike Fiat V1's
    informational-only authenticator check -- a tampered frame must be
    rejected outright, never accepted-but-flagged."""
    serial_be = (0x55667788).to_bytes(4, "big")
    iv = hitag2_build_iv(cnt=0x042, btn=1, seed=0)
    raw = hitag2_encrypt_from_iv(serial_be, iv)
    data = int.from_bytes(bytes(raw[0:8]), "big")
    key_2 = (raw[8] << 16) | (raw[9] << 8) | raw[10]

    good_signal = _build_one_long_frame_signal(1, data, key_2)
    decoded = decode_renault_v1(good_signal)
    assert decoded is not None  # control: the untampered frame decodes fine
    assert decoded["serial"] == 0x55667788

    tampered_key_2 = key_2 ^ 0x01  # flip one bit of the checksum byte raw[10]
    bad_signal = _build_one_long_frame_signal(1, data, tampered_key_2)
    assert decode_renault_v1(bad_signal) is None
