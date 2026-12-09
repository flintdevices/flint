"""PSA round-trip tests (issue #254, ProtoPirate port)."""
from tools.rf.subghz_protocols.psa import (
    _build_mode36_block,
    _calculate_checksum,
    _direct_xor_allowed_by_key2,
    _second_stage_xor_decrypt,
    _second_stage_xor_encrypt,
    _setup_byte_buffer,
    decode_psa,
    encode_with_key_psa,
    psa_tea_encrypt,
)


def test_second_stage_xor_encrypt_inverts_decrypt_across_a_spread_of_blocks():
    for seed in (0x00, 0x11223344, 0xAABBCCDD, 0xFFEEDDCC):
        buffer = bytearray(48)
        # Fill a plausible ciphertext block, including buffer[8]/[9] (E6/E7
        # for the encrypt direction).
        for i in range(2, 10):
            buffer[i] = (seed + i * 7) & 0xFF

        # Decrypt to get a plaintext P[0..5], then re-encrypt that
        # plaintext under the SAME E6/E7 and confirm we get the original
        # ciphertext bytes[2..7] back.
        e6, e7 = buffer[8], buffer[9]
        original = bytes(buffer[2:8])
        _second_stage_xor_decrypt(buffer)
        plaintext = bytes(buffer[2:8])

        buffer[2:8] = plaintext
        buffer[8] = e6
        buffer[9] = e7
        _second_stage_xor_encrypt(buffer)
        assert bytes(buffer[2:8]) == original


def test_direct_xor_allowed_by_key2_matches_the_public_routing_rule():
    # lo < 3 -> always allowed, regardless of the high nibble (0xC only
    # masks bits 2-3, which live inside the low nibble itself).
    for hi in range(0, 0x100, 0x10):
        assert _direct_xor_allowed_by_key2(hi | 0) is True
        assert _direct_xor_allowed_by_key2(hi | 1) is True
        assert _direct_xor_allowed_by_key2(hi | 2) is True
    # lo in [3,7): allowed only if lo itself has bit 2 or 3 set (byte & 0xC
    # never touches the high nibble -- 0xC == 0b1100, bits 2-3 only).
    assert _direct_xor_allowed_by_key2(0x03) is False
    assert _direct_xor_allowed_by_key2(0x04) is True
    assert _direct_xor_allowed_by_key2(0x06) is True
    assert _direct_xor_allowed_by_key2(0xF4) is True  # high nibble irrelevant
    # lo >= 7: never allowed.
    assert _direct_xor_allowed_by_key2(0x07) is False
    assert _direct_xor_allowed_by_key2(0xFF) is False


def test_decode_rejects_empty_and_garbage_data():
    assert decode_psa("") is None
    assert decode_psa("1 2 3") is None
    assert decode_psa("not durations") is None


def test_mode23_round_trips_serial_counter_and_button_with_no_key_material():
    serial = (0x112233).to_bytes(3, "big")
    data = encode_with_key_psa(serial, counter=42, bits=80, te=0)
    assert data is not None

    decoded = decode_psa(data)
    assert decoded is not None
    assert decoded["protocol"] == "PSA"
    assert decoded["mode"] == 0x23
    assert decoded["encrypted"] is False
    assert decoded["serial"] == 0x112233
    assert decoded["counter"] == 42
    assert decoded["button"] == 2
    assert decoded["bit_len"] == 80


def test_mode23_round_trips_across_a_spread_of_serials_and_counters():
    for serial_int, counter in [
        (0x000000, 0),
        (0xFFFFFF, 0xFFFF),
        (0xDEADBE, 1),
        (0xC0FFEE, 0x1234),
        (0x010203, 0x7FFF),
        (0xA5A5A5, 0x0001),
    ]:
        serial = serial_int.to_bytes(3, "big")
        data = encode_with_key_psa(serial, counter=counter, bits=80, te=0)
        assert data is not None
        decoded = decode_psa(data)
        assert decoded is not None, f"serial={serial_int:#x} counter={counter:#x} failed to decode"
        assert decoded["encrypted"] is False, f"serial={serial_int:#x} counter={counter:#x} reported encrypted"
        assert decoded["serial"] == serial_int
        assert decoded["counter"] == (counter & 0xFFFF)
        assert decoded["button"] == 2


def test_encode_rejects_an_unsupported_bit_count():
    serial = (0x000001).to_bytes(3, "big")
    assert encode_with_key_psa(serial, counter=0, bits=57, te=0) is None


def test_encode_rejects_a_key_too_short_to_hold_a_serial():
    assert encode_with_key_psa(b"\x00\x01", counter=0, bits=80, te=0) is None


def test_decode_scans_past_leading_noise():
    serial = (0x0A0B0C).to_bytes(3, "big")
    data = encode_with_key_psa(serial, counter=1, bits=80, te=0)
    assert data is not None
    noisy = "500 -500 " + data
    decoded = decode_psa(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x0A0B0C


def test_decode_rejects_a_truncated_frame():
    serial = (0x0A0B0C).to_bytes(3, "big")
    data = encode_with_key_psa(serial, counter=1, bits=80, te=0)
    assert data is not None
    truncated = " ".join(data.split(" ")[:-20])
    assert decode_psa(truncated) is None


def test_mode36_frame_is_reported_as_detected_but_unresolved():
    # Force a Key2 high byte that fails _direct_xor_allowed_by_key2 (lo=7,
    # high nibble bits 2-3 clear) so the decoded frame is routed to Mode
    # 0x36, matching real firmware's own "TEA BF deferred" scope: we expect
    # detection (protocol/key1/key2 populated) but no serial/counter/button.
    key1, key2 = _build_mode36_block(serial=0x445566, counter=99, button=2)
    # high byte low nibble = 7 -> never allowed; low byte's bit 0 forced to 1
    # so the frame's last Manchester bit doesn't physically merge with the
    # end-of-frame marker (see encode_with_key_psa's module-docstring note
    # on the same merge ambiguity in _build_mode23_frame).
    key2 = (key2 & 0x00FE) | 0x0701
    # The decoder's own sync-nibble gate ((key1_high >> 16) & 0xF == 0xA) is
    # checked before mode routing even happens; force it here the same way
    # encode_with_key_psa does for Mode 0x23, so this synthetic frame clears
    # that gate and actually reaches the Mode 0x23/0x36 routing decision.
    key1 = (key1 & ~(0xF << 48)) | (0xA << 48)

    buffer = _setup_byte_buffer(key1 & 0xFFFFFFFF, (key1 >> 32) & 0xFFFFFFFF, key2)
    assert _direct_xor_allowed_by_key2(buffer[8]) is False

    # Build the raw 80-bit frame (slow framing) directly from key1/key2 and
    # confirm decode_psa reports it unresolved rather than crashing or
    # fabricating data.
    from tools.rf.subghz_protocols.psa import _emit, _format_edges, _merge_adjacent, _SLOW_SHORT, _SLOW_LONG, _SLOW_END

    raw: list[tuple[bool, int]] = []
    for _ in range(80):
        _emit(raw, True, _SLOW_SHORT)
        _emit(raw, False, _SLOW_SHORT)
    _emit(raw, False, _SLOW_SHORT)
    _emit(raw, True, _SLOW_LONG)
    _emit(raw, False, _SLOW_SHORT)
    for bit_i in range(63, -1, -1):
        bit_value = (key1 >> bit_i) & 1
        if bit_value:
            _emit(raw, True, _SLOW_SHORT)
            _emit(raw, False, _SLOW_SHORT)
        else:
            _emit(raw, False, _SLOW_SHORT)
            _emit(raw, True, _SLOW_SHORT)
    for bit_i in range(15, -1, -1):
        bit_value = (key2 >> bit_i) & 1
        if bit_value:
            _emit(raw, True, _SLOW_SHORT)
            _emit(raw, False, _SLOW_SHORT)
        else:
            _emit(raw, False, _SLOW_SHORT)
            _emit(raw, True, _SLOW_SHORT)
    _emit(raw, True, _SLOW_END)
    _emit(raw, False, _SLOW_END)
    data = _format_edges(_merge_adjacent(raw))

    decoded = decode_psa(data)
    assert decoded is not None
    assert decoded["protocol"] == "PSA"
    assert decoded["mode"] == 0x36
    assert decoded["encrypted"] is True
    assert decoded["serial"] is None
    assert decoded["counter"] is None
    assert decoded["button"] is None
    assert decoded["key1"] == key1 & ((1 << 64) - 1)
    assert decoded["key2"] == key2


def test_mode36_tea_output_is_deterministic():
    # Mode 0x36's working key is derived from the serial, which lives
    # inside the ciphertext it would decrypt -- this port can't close the
    # round trip (see module docstring), but the encrypt primitive itself
    # must still be a pure, deterministic function of its inputs.
    key1_a, key2_a = _build_mode36_block(serial=0x123456, counter=0xABCDEF, button=2)
    key1_b, key2_b = _build_mode36_block(serial=0x123456, counter=0xABCDEF, button=2)
    assert (key1_a, key2_a) == (key1_b, key2_b)

    key1_c, key2_c = _build_mode36_block(serial=0x123457, counter=0xABCDEF, button=2)
    assert (key1_c, key2_c) != (key1_a, key2_a)


def test_tea_encrypt_matches_the_literal_round_structure():
    # Sanity check against hand evaluation of one round with an all-zero
    # key and all-zero input: k_idx1=0 is taken before sum is incremented
    # (temp0 = key[0] + 0 = 0), sum becomes DELTA, v0 updates to
    # 0 ^ (0 + 0) = 0 still (since v1=0 the inner expression is 0), then
    # k_idx2 = (DELTA >> 11) & 3 is taken from the incremented sum.
    v0, v1 = psa_tea_encrypt(0, 0, (0, 0, 0, 0))
    assert isinstance(v0, int) and isinstance(v1, int)
    assert 0 <= v0 <= 0xFFFFFFFF
    assert 0 <= v1 <= 0xFFFFFFFF
    # All-zero input/key is a fixed point for classic TEA only if the
    # nonlinear mixing also collapses to zero every round -- verify it does
    # NOT trivially stay zero (delta accumulation alone would break that),
    # confirming the round actually executed rather than being a no-op.
    assert (v0, v1) != (0, 0)


def test_checksum_matches_the_nibble_sum_formula():
    buffer = bytearray(48)
    buffer[2:8] = bytes([0x12, 0x34, 0x56, 0x78, 0x9A, 0xBC])
    _calculate_checksum(buffer)
    expected = 0
    for i in range(2, 8):
        expected += (buffer[i] & 0xF) + ((buffer[i] >> 4) & 0xF)
    assert buffer[11] == (expected * 0x10) & 0xFF
