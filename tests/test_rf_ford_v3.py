"""Ford V3 (decode-only, no cipher, two concurrent decode paths) tests
(issue #259, ProtoPirate port).

There is no real encoder in the origin firmware (same as fiat_v2.py), so
these tests build raw signal strings directly.

- The "US" (cell) path uses the same two-cells-per-bit encoding as
  fiat_v2's own test helper, plus a trailing out-of-tolerance pulse to
  force `_CellDecoder._process()`.
- The "EU" (Manchester) path needs a genuinely different builder: Ford
  V3's Manchester FSM uses the *natural* (non-inverted) level-to-event
  mapping, under which a naive "always exactly 2 fixed pulses per bit"
  encoding does not hold a constant pulses-per-bit ratio (unlike every
  other Manchester module in this registry, which happens to use the
  *inverted* mapping where that trick works). `_manchester_signal_from_raw`
  instead does a small per-bit search, trying 1-4 strictly-alternating
  pulses against the module's own `_manchester_advance` state machine and
  keeping the first sequence that emits exactly the target bit, threading
  the resulting FSM state into the next bit (no assumed reset to MID1
  after every bit). Pulse levels are derived purely from the running
  alternation, never chosen independently -- picking a level directly can
  silently reproduce the previous pulse's level, which would physically
  merge into a single out-of-tolerance pulse before ever reaching the
  decoder.
"""
import itertools

from tools.rf.subghz_protocols.ford_v3 import (
    _M_EVENT_LONG_HIGH,
    _M_EVENT_LONG_LOW,
    _M_EVENT_SHORT_HIGH,
    _M_EVENT_SHORT_LOW,
    _M_MID1,
    _manchester_advance,
    decode_ford_v3,
)

_TE_SHORT = 240
_TE_LONG = 480


def _bits_of(raw: bytes, bit_count: int) -> list[int]:
    bits = []
    for bit_index in range(bit_count):
        byte = raw[bit_index >> 3]
        bits.append((byte >> (7 - (bit_index & 7))) & 1)
    return bits


def _cell_signal_from_raw(raw: bytes) -> str:
    """Two cells per bit (1 -> [1, 0], 0 -> [0, 1]), run-length-merged into
    short/long pulses -- the US/cell path's own decoding, reversed -- plus
    a trailing out-of-tolerance pulse to trigger `_CellDecoder._process()`.
    """
    cells: list[int] = []
    for bit in _bits_of(raw, len(raw) * 8):
        cells += [1, 0] if bit else [0, 1]

    pulses: list[tuple[bool, int]] = []
    i = 0
    while i < len(cells):
        level = bool(cells[i])
        if i + 1 < len(cells) and cells[i + 1] == cells[i]:
            pulses.append((level, _TE_LONG))
            i += 2
        else:
            pulses.append((level, _TE_SHORT))
            i += 1
    pulses.append((not pulses[-1][0], 5000))
    return " ".join(str(d if lvl else -d) for lvl, d in pulses)


def _event_for(level: bool, is_long: bool) -> int:
    if level:
        return _M_EVENT_LONG_HIGH if is_long else _M_EVENT_SHORT_HIGH
    return _M_EVENT_LONG_LOW if is_long else _M_EVENT_SHORT_LOW


def _find_pulses_for_bit(
    state: int, start_level: bool, target_bit: int, max_len: int = 4
) -> tuple[tuple[bool, ...], int, bool]:
    for length in range(1, max_len + 1):
        for lens in itertools.product([False, True], repeat=length):
            trial_state = state
            bits_out: list[bool] = []
            lvl = start_level
            for is_long in lens:
                trial_state, bit = _manchester_advance(trial_state, _event_for(lvl, is_long))
                if bit is not None:
                    bits_out.append(bit)
                lvl = not lvl
            if bits_out == [bool(target_bit)]:
                return lens, trial_state, lvl
    raise RuntimeError(f"no pulse sequence found for bit={target_bit} state={state}")


def _manchester_signal_from_raw(raw: bytes) -> str:
    bits = _bits_of(raw, len(raw) * 8)
    state = _M_MID1
    lvl = True
    data_edges: list[tuple[bool, int]] = []
    for bit in bits:
        lens, state, next_lvl = _find_pulses_for_bit(state, lvl, bit)
        cur = lvl
        for is_long in lens:
            data_edges.append((cur, _TE_LONG if is_long else _TE_SHORT))
            cur = not cur
        lvl = cur

    # Preamble/kickoff level must be the opposite of the first data pulse's
    # level, else it would physically merge into one out-of-tolerance pulse.
    kickoff_level = not data_edges[0][0]
    preamble_start = kickoff_level
    edges: list[tuple[bool, int]] = []
    plvl = preamble_start
    for _ in range(32):
        edges.append((plvl, _TE_SHORT))
        plvl = not plvl
    edges.append((kickoff_level, _TE_LONG))
    edges += data_edges
    edges.append((not data_edges[-1][0], 5000))
    return " ".join(str(d if lvl else -d) for lvl, d in edges)


def _build_us_raw(serial: int, button: int, flag: int, counter: int) -> bytes:
    raw = bytearray(13)
    raw[0] = 0xFF
    raw[1] = (serial >> 24) & 0xFF
    raw[2] = (serial >> 16) & 0xFF
    raw[3] = (serial >> 8) & 0xFF
    raw[4] = serial & 0xFF
    raw[5] = flag
    raw[6] = button
    raw[7] = (counter >> 8) & 0xFF
    raw[8] = counter & 0xFF
    return bytes(raw)


def _build_eu_raw(serial: int, unlock: bool, counter: int) -> bytes:
    """`counter` is the value the EU variant should *decode to*; the wire
    bytes carry its bitwise complement, since `_parse_fields` complements
    raw[7]/raw[8] back on the way out."""
    raw = bytearray(13)
    raw[1] = (serial >> 24) & 0xFF
    raw[2] = (serial >> 16) & 0xFF
    raw[3] = (serial >> 8) & 0xFF
    raw[4] = serial & 0xFF
    raw[6] = 1 if unlock else 0
    raw[7] = (~((counter >> 8) & 0xFF)) & 0xFF
    raw[8] = (~(counter & 0xFF)) & 0xFF
    return bytes(raw)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_ford_v3("") is None
    assert decode_ford_v3("1 2 3") is None
    assert decode_ford_v3("not durations") is None


def test_decode_rejects_pure_noise():
    noise = " ".join(str(v) for v in [300, -400, 500, -600, 125, -125] * 20)
    assert decode_ford_v3(noise) is None


def test_decodes_a_us_cell_frame():
    raw = _build_us_raw(serial=0x11223344, button=0x01, flag=0x80, counter=0xABCD)
    decoded = decode_ford_v3(_cell_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["protocol"] == "Ford V3"
    assert decoded["variant"] == "US"
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 0xABCD
    assert decoded["button_name"] == "Lock"
    assert decoded["flag"] == 0x80
    assert decoded["bit_len"] == 104
    assert decoded["encrypted"] is False


def test_decodes_a_us_cell_frame_unlock_button():
    raw = _build_us_raw(serial=0xDEADBEEF, button=0x02, flag=0x80, counter=0x1234)
    decoded = decode_ford_v3(_cell_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["button_name"] == "Unlock"


def test_decode_rejects_a_us_frame_with_invalid_button():
    raw = _build_us_raw(serial=0x11223344, button=0x03, flag=0x80, counter=0xABCD)
    assert decode_ford_v3(_cell_signal_from_raw(raw)) is None


def test_decode_rejects_a_us_frame_without_the_flag_bit():
    raw = _build_us_raw(serial=0x11223344, button=0x01, flag=0x00, counter=0xABCD)
    assert decode_ford_v3(_cell_signal_from_raw(raw)) is None


def test_decode_rejects_a_us_frame_with_all_zero_serial():
    raw = _build_us_raw(serial=0x00000000, button=0x01, flag=0x80, counter=0xABCD)
    assert decode_ford_v3(_cell_signal_from_raw(raw)) is None


def test_decode_rejects_a_us_frame_with_all_ones_serial():
    raw = _build_us_raw(serial=0xFFFFFFFF, button=0x01, flag=0x80, counter=0xABCD)
    assert decode_ford_v3(_cell_signal_from_raw(raw)) is None


def test_decode_scans_past_leading_noise_for_the_us_path():
    raw = _build_us_raw(serial=0x55667788, button=0x02, flag=0x80, counter=0x42)
    noisy = "600 -600 " + _cell_signal_from_raw(raw)
    decoded = decode_ford_v3(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x55667788


def test_decode_rejects_a_truncated_us_frame():
    raw = _build_us_raw(serial=0x0A0B0C0D, button=0x01, flag=0x80, counter=0xABCD)
    full = _cell_signal_from_raw(raw)
    parts = full.split(" ")
    truncated = " ".join(parts[: len(parts) // 2])
    assert decode_ford_v3(truncated) is None


def test_decodes_an_eu_manchester_frame():
    raw = _build_eu_raw(serial=0x55667788, unlock=True, counter=0x5432)
    decoded = decode_ford_v3(_manchester_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["protocol"] == "Ford V3"
    assert decoded["variant"] == "EU"
    assert decoded["serial"] == 0x55667788
    assert decoded["counter"] == 0x5432
    assert decoded["button_name"] == "Unlock"
    assert decoded["flag"] == 0
    assert decoded["bit_len"] == 104
    assert decoded["encrypted"] is False


def test_decodes_an_eu_manchester_frame_lock_button():
    raw = _build_eu_raw(serial=0x11223344, unlock=False, counter=0x0001)
    decoded = decode_ford_v3(_manchester_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["button_name"] == "Lock"


def test_decode_scans_past_leading_noise_for_the_eu_path():
    raw = _build_eu_raw(serial=0x99887766, unlock=True, counter=0x0F0F)
    noisy = "600 -600 " + _manchester_signal_from_raw(raw)
    decoded = decode_ford_v3(noisy)
    assert decoded is not None
    assert decoded["variant"] == "EU"
    assert decoded["serial"] == 0x99887766


def test_decode_rejects_a_truncated_eu_frame():
    raw = _build_eu_raw(serial=0x0A0B0C0D, unlock=True, counter=0x1111)
    full = _manchester_signal_from_raw(raw)
    parts = full.split(" ")
    truncated = " ".join(parts[: len(parts) // 2])
    assert decode_ford_v3(truncated) is None
