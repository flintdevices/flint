"""PSA Mode 0x36 bruteforce engine tests (issue #275, ProtoPirate port).

The real search ranges are two 16.7M-candidate windows -- far too slow
to exhaust in a unit test -- so every test narrows `bf1_range`/
`bf2_range` to a single candidate around a planted answer, built with
the *same* TEA primitives the search itself uses (no shortcuts: these
are forward-encryptions of a chosen plaintext, not canned fixtures).
"""
from tools.rf.psa_bruteforce_engine import (
    STATUS_CANCELLED,
    STATUS_FOUND,
    STATUS_NOT_FOUND,
    _BF1_START,
    _BF2_KEY_SCHEDULE,
    _crc16_bf2,
    _u32,
    run,
)
from tools.rf.subghz_protocols.psa import (
    _BF1_CONST_U4,
    _BF1_CONST_U5,
    _BF1_KEY_SCHEDULE,
    _build_mode36_block,
    _unpack_tea_result_to_buffer,
    psa_tea_encrypt,
)


def _build_bf2_frame(serial: int, button: int, counter_upper20: int, bf_counter: int) -> tuple[tuple[int, int], int]:
    """Forward-encrypts a chosen plaintext with the exact working key
    BF2's own XOR-with-counter scheme derives for `bf_counter`, then
    repacks it the same way `_setup_byte_buffer`/`_prepare_tea_data`
    (psa.py) would read it back -- the inverse of `run()`'s BF2 branch.

    `decrypted_counter`'s low byte is not independently choosable: it's
    literally the CRC16's high byte on the wire (`expected_crc = dec_v1
    & 0xFFFF` covers the same two bytes `_fill_result_from_buffer` reads
    as the counter's low byte plus the byte below it) -- a real
    protocol field-packing overlap, not a test shortcut. `counter_upper20`
    (bits 8..27 of the eventual counter) is the only part this builder
    can pick freely; it returns the actual resulting counter alongside
    the (key1, key2) pair.
    """
    nibble = (counter_upper20 >> 16) & 0xF
    byte_l2 = counter_upper20 & 0xFF
    byte_l3 = (counter_upper20 >> 8) & 0xFF

    v0 = ((serial & 0xFFFFFF) << 8) | ((button & 0xF) << 4) | nibble
    crc_buffer = bytes((
        (v0 >> 24) & 0xFF, (v0 >> 8) & 0xFF, (v0 >> 16) & 0xFF, v0 & 0xFF,
        byte_l3, byte_l2,
    ))
    crc16 = _crc16_bf2(crc_buffer)
    v1 = (byte_l3 << 24) | (byte_l2 << 16) | crc16

    working_key = tuple(_u32(_BF2_KEY_SCHEDULE[i] ^ bf_counter) for i in range(4))
    w0, w1 = psa_tea_encrypt(v0, v1, working_key)

    buffer = bytearray(48)
    _unpack_tea_result_to_buffer(buffer, w0, w1)

    key1_high = (buffer[2] << 8) | buffer[3]
    key1_low = (buffer[4] << 24) | (buffer[5] << 16) | (buffer[6] << 8) | buffer[7]
    key2 = (buffer[8] << 8) | buffer[9]
    key1 = ((key1_high << 32) | key1_low) & ((1 << 64) - 1)

    actual_counter = (crc16 >> 8) | (byte_l2 << 8) | (byte_l3 << 16) | (nibble << 24)
    return (key1, key2), actual_counter


def test_bf1_finds_a_planted_answer():
    serial, counter, button = 0x112233, 0x4455, 0x3
    key1, key2 = _build_mode36_block(serial, counter, button)
    bf_counter = _BF1_START | (serial & 0xFFFFFF)

    result = run(key1, key2, bf1_range=(bf_counter, bf_counter + 1), bf2_range=(0, 1))

    assert result["status"] == STATUS_FOUND
    assert result["decrypted_serial"] == serial
    assert result["decrypted_counter"] == counter
    assert result["decrypted_button"] == button
    assert result["decrypted_type"] == 0x36


def test_bf2_finds_a_planted_answer():
    # BF2's own gate (`counter & 0xFFFFFF == dec_v0 >> 8`) requires the
    # searched counter's low 24 bits to equal the plaintext's serial --
    # same invariant as BF1's `bf_counter = _BF1_START | serial`.
    serial, button, counter_upper20 = 0xABCDEF, 0x7, 0x12345
    bf_counter = 0xF3000000 | (serial & 0xFFFFFF)
    (key1, key2), expected_counter = _build_bf2_frame(serial, button, counter_upper20, bf_counter)

    result = run(key1, key2, bf1_range=(0, 1), bf2_range=(bf_counter, bf_counter + 1))

    assert result["status"] == STATUS_FOUND
    assert result["decrypted_serial"] == serial
    assert result["decrypted_counter"] == expected_counter
    assert result["decrypted_button"] == button


def test_reports_not_found_when_the_answer_is_outside_both_ranges():
    serial, counter, button = 0x112233, 0x4455, 0x3
    key1, key2 = _build_mode36_block(serial, counter, button)
    bf_counter = _BF1_START | (serial & 0xFFFFFF)

    # Deliberately exclude the planted answer from both ranges.
    result = run(key1, key2, bf1_range=(bf_counter + 1, bf_counter + 2), bf2_range=(0, 1))

    assert result["status"] == STATUS_NOT_FOUND
    assert result["progress_current"] == result["progress_total"]


def test_cancel_stops_the_search_immediately():
    serial, counter, button = 0x112233, 0x4455, 0x3
    key1, key2 = _build_mode36_block(serial, counter, button)

    result = run(
        key1, key2,
        cancel=lambda: True,
        bf1_range=(_BF1_START, _BF1_START + 1000),
        bf2_range=(0, 1),
    )

    assert result["status"] == STATUS_CANCELLED
    assert result["progress_current"] == 0


def test_progress_callback_fires_with_the_correct_total():
    # Use serial=0 so bf_counter lands exactly on a 4096-aligned value --
    # on_progress only fires every 4096 candidates (the real firmware's
    # own interval), and the range here is just the single candidate.
    serial, counter, button = 0x000000, 0x4455, 0x3
    key1, key2 = _build_mode36_block(serial, counter, button)
    bf_counter = _BF1_START | (serial & 0xFFFFFF)
    assert bf_counter & 0xFFF == 0

    seen: list[tuple[int, int]] = []
    result = run(
        key1, key2,
        on_progress=lambda cur, total: seen.append((cur, total)),
        bf1_range=(bf_counter, bf_counter + 1),
        bf2_range=(0, 1),
    )

    assert result["status"] == STATUS_FOUND
    assert seen, "on_progress should have fired at least once"
    assert all(total == 2 for _cur, total in seen)  # (1 bf1 candidate) + (1 bf2 candidate)


def test_bf1_and_bf2_key_schedules_are_the_real_firmware_constants():
    assert _BF1_KEY_SCHEDULE == (0x4A434915, 0xD6743C2B, 0x1F29D308, 0xE6B79A64)
    assert _BF2_KEY_SCHEDULE == (0x4039C240, 0xEDA92CAB, 0x4306C02A, 0x02192A04)
    assert _BF1_CONST_U4 == 0x0E0F5C41
    assert _BF1_CONST_U5 == 0x0F5C4123
