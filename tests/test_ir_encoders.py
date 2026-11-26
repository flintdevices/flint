"""Tests for IR protocol encoders.

Expected waveforms are derived from the Flipper Zero firmware layouts
(lib/infrared/encoder_decoder/*): each test decodes the produced timings back
into bits and compares against the bit order the C code packs into its data
words (LSB first).
"""
import re
from pathlib import Path

import pytest

from tools.ir._encoders import (
    _encode_nec,
    _encode_rc5,
    _encode_rc6,
    _encode_sirc,
    _manchester,
    encode_parsed,
    split_long_gaps,
    timings_to_bytes,
)
from tools.ir._parser import parse_ir_file

_DATA = Path(__file__).resolve().parent.parent / "tools" / "ir" / "data"


# --- decoding helpers --------------------------------------------------------------

def _word_bits(value: int, nbits: int) -> list[int]:
    """Bits of a Flipper data word in transmission order (LSB first)."""
    return [(value >> i) & 1 for i in range(nbits)]


def _decode_pdwm(timings: list[int], start: int, n_bits: int, space_threshold: int) -> list[int]:
    """Decode ``n_bits`` (mark, space) pairs starting at ``timings[start]``; bit = long space."""
    bits = []
    for i in range(n_bits):
        space = timings[start + 2 * i + 1]
        bits.append(1 if space > space_threshold else 0)
    return bits


def _parsed(protocol: str, address: str, command: str) -> dict:
    out = encode_parsed({"name": "T_000", "protocol": protocol, "address": address, "command": command})
    assert out is not None
    return out


def _timings(entry: dict) -> list[int]:
    data = entry["data"]
    return [int.from_bytes(data[i:i + 2], "big") for i in range(0, len(data), 2)]


def _assert_wire_shape(timings: list[int]) -> None:
    assert len(timings) % 2 == 1, "must start and end with a mark"
    assert all(t > 0 for t in timings), "no zero-length filler samples"


# --- NEC family --------------------------------------------------------------------

def test_nec_layout_and_stop_bit():
    t = _encode_nec(0x04, 0x08)
    _assert_wire_shape(t)
    assert t[:2] == [9000, 4500]
    assert len(t) == 2 + 32 * 2 + 1            # preamble + 32 bits + stop mark
    assert t[-1] == 560
    bits = _decode_pdwm(t, 2, 32, 1000)
    assert bits == _word_bits(0x04 | (0xFB << 8) | (0x08 << 16) | (0xF7 << 24), 32)


def test_necext_uses_command_high_byte_verbatim():
    # Two real IRDB entries have cmd_hi != ~cmd_lo; the old encoder forced the complement.
    t = _timings(_parsed("NECext", "00 DF 00 00", "0A 15 00 00"))
    bits = _decode_pdwm(t, 2, 32, 1000)
    assert bits == _word_bits(0xDF00 | (0x150A << 16), 32)


def test_nec42_matches_flipper_word_layout():
    addr, cmd = 0x1234, 0xA5
    t = _timings(_parsed("NEC42", "34 12 00 00", "A5 00 00 00"))
    _assert_wire_shape(t)
    assert len(t) == 2 + 42 * 2 + 1
    # C: data1 = addr13 | ~addr13<<13 | (cmd&0x3F)<<26 ; data2 = (cmd&0xC0)>>6 | (~cmd&0xFF)<<2
    data1 = (addr & 0x1FFF) | ((~addr & 0x1FFF) << 13) | ((cmd & 0x3F) << 26)
    data2 = ((cmd & 0xC0) >> 6) | ((~cmd & 0xFF) << 2)
    expected = _word_bits(data1, 32) + _word_bits(data2, 10)
    assert _decode_pdwm(t, 2, 42, 1000) == expected


def test_nec42ext_matches_flipper_word_layout():
    addr, cmd = 0x2ABCDEF, 0xBEEF
    t = _timings(_parsed("NEC42ext", "EF CD AB 02", "EF BE 00 00"))
    data1 = (addr & 0x3FFFFFF) | ((cmd & 0x3F) << 26)
    data2 = (cmd & 0xFFC0) >> 6
    expected = _word_bits(data1, 32) + _word_bits(data2, 10)
    assert _decode_pdwm(t, 2, 42, 1000) == expected


def test_samsung32_layout():
    t = _timings(_parsed("Samsung32", "0E 00 00 00", "0B 00 00 00"))
    _assert_wire_shape(t)
    assert t[:2] == [4500, 4500]
    assert _decode_pdwm(t, 2, 32, 1000) == _word_bits(0x0E | (0x0E << 8) | (0x0B << 16) | (0xF4 << 24), 32)


def test_rca_layout():
    addr, cmd = 0x0F, 0x54
    t = _timings(_parsed("RCA", "0F 00 00 00", "54 00 00 00"))
    _assert_wire_shape(t)
    assert t[:2] == [4000, 4000]
    assert len(t) == 2 + 24 * 2 + 1
    data = (addr & 0xF) | (cmd << 4) | ((~addr & 0xF) << 12) | ((~cmd & 0xFF) << 16)
    assert _decode_pdwm(t, 2, 24, 1500) == _word_bits(data, 24)


def test_pioneer_sends_two_frames_32_bits_each():
    entry = _parsed("Pioneer", "A5 00 00 00", "1C 00 00 00")
    t = _timings(entry)
    _assert_wire_shape(t)
    frame_len = 2 + 32 * 2 + 1
    assert len(t) == 2 * frame_len + 1
    assert t[frame_len] == 26000
    assert t[:frame_len] == t[frame_len + 1:]
    bits = _decode_pdwm(t, 2, 32, 1000)
    assert bits == _word_bits(0xA5 | (0x5A << 8) | (0x1C << 16) | (0xE3 << 24), 32)
    assert entry["freq"] == 40000


def test_kaseikyo_is_a_valid_panasonic_frame():
    t = _timings(_parsed("Kaseikyo", "41 54 32 00", "05 00 00 00"))
    _assert_wire_shape(t)
    assert t[:2] == [3456, 1728]
    assert len(t) == 2 + 48 * 2 + 1
    bits = _decode_pdwm(t, 2, 48, 864)
    byts = [sum(b << i for i, b in enumerate(bits[o:o + 8])) for o in range(0, 48, 8)]
    assert byts[0] | (byts[1] << 8) == 0x3254                      # vendor id
    assert byts[2] & 0xF == ((byts[0] ^ byts[1]) & 0xF) ^ ((byts[0] ^ byts[1]) >> 4)  # vendor parity
    assert byts[5] == byts[2] ^ byts[3] ^ byts[4]                  # frame parity
    command = (byts[3] >> 4) | ((byts[4] & 0x3F) << 4)
    assert command == 0x05


# --- Sony SIRC ---------------------------------------------------------------------

def test_sirc_is_lsb_first_with_three_frames():
    t = _encode_sirc(addr=0x01, cmd=0x15)       # TV power-ish: cmd 0b0010101
    _assert_wire_shape(t)
    frame = 2 + 12 * 2 - 1
    assert len(t) == 3 * frame + 2
    marks = t[2:frame:2]                         # the 12 bit marks of frame 1
    bits = [1 if m == 1200 else 0 for m in marks]
    assert bits == _word_bits(0x15 | (0x01 << 7), 12)   # cmd first, LSB first
    # frames are 45 ms start-to-start
    assert sum(t[:frame]) + t[frame] == 45000


def test_sirc_variants_bit_counts():
    for protocol, nbits in (("SIRC", 12), ("SIRC15", 15), ("SIRC20", 20)):
        t = _timings(_parsed(protocol, "01 00 00 00", "15 00 00 00"))
        frame = 2 + nbits * 2 - 1
        assert len(t) == 3 * frame + 2, protocol
        _assert_wire_shape(t)


# --- Manchester (RC5 / RC6) --------------------------------------------------------

def _units(timings: list[int], unit: int, lead_space: bool) -> list[bool]:
    """Expand mark/space durations to per-unit levels (True = mark)."""
    levels: list[bool] = [False] if lead_space else []
    is_mark = True
    for d in timings:
        levels += [is_mark] * round(d / unit)
        is_mark = not is_mark
    return levels


def _rc5_decode(timings: list[int]) -> list[int]:
    levels = _units(timings, 888, lead_space=True)      # first bit is the start bit = 1 → space,mark
    if len(levels) % 2:
        levels.append(False)                            # trailing idle half of a final 0 bit
    bits = []
    for i in range(0, len(levels), 2):
        pair = (levels[i], levels[i + 1])
        assert pair in ((False, True), (True, False)), pair
        bits.append(1 if pair == (False, True) else 0)
    return bits


@pytest.mark.parametrize("addr,cmd", [(0, 0), (5, 12), (16, 12), (31, 63), (0x10, 0x11)])
def test_rc5_roundtrip(addr, cmd):
    t = _encode_rc5(addr, cmd)
    _assert_wire_shape(t)
    bits = _rc5_decode(t)
    assert len(bits) == 14
    assert bits[:3] == [1, 1, 0]                         # start, field (cmd<64 → 1), toggle
    assert bits[3:8] == [(addr >> i) & 1 for i in range(4, -1, -1)]
    assert bits[8:] == [(cmd >> i) & 1 for i in range(5, -1, -1)]


def test_rc5x_is_marked_by_second_start_bit_like_flipper():
    assert _rc5_decode(_encode_rc5(1, 0x10))[1] == 1
    assert _rc5_decode(_encode_rc5(1, 0x10, extended=True))[1] == 0
    assert _rc5_decode(_parsed_timings("RC5X", "13 00 00 00", "10 00 00 00"))[1] == 0


def _parsed_timings(protocol, address, command):
    return _timings(_parsed(protocol, address, command))


def test_rc5_never_emits_zero_length_mark():
    for addr in range(0, 32, 5):
        assert 0 not in _encode_rc5(addr, 12)


def test_rc6_roundtrip_polarity_and_double_toggle():
    addr, cmd = 0x12, 0x34
    t = _encode_rc6(addr, cmd)
    _assert_wire_shape(t)
    assert t[:2] == [2666, 889]
    levels = _units(t[2:], 444, lead_space=False)
    # RC6: 1 = mark,space ; 0 = space,mark ; toggle bit (index 4) has 2-unit halves
    pos, bits = 0, []
    for i in range(21):
        width = 2 if i == 4 else 1
        first, second = levels[pos], levels[pos + width] if pos + width < len(levels) else False
        bits.append(1 if (first, second) == (True, False) else 0)
        pos += 2 * width
    assert bits[:5] == [1, 0, 0, 0, 0]
    assert bits[5:13] == [(addr >> i) & 1 for i in range(7, -1, -1)]
    assert bits[13:] == [(cmd >> i) & 1 for i in range(7, -1, -1)]
    assert pos <= len(levels) + 1


def test_manchester_drops_idle_and_merges_halves():
    # RC5 polarity: 1 = space→mark, 0 = mark→space. [1, 0] = S M | M S → M(2u) after dropping idle
    assert _manchester([1, 0], 100) == [200]
    assert _manchester([0, 1], 100) == [100, 200, 100]      # M S | S M → M, S(2u), M


def test_manchester_polarity_flag_inverts_levels():
    assert _manchester([1], 100, one_space_first=False) == [100]       # M S → M
    assert _manchester([1], 100, one_space_first=True) == [100]        # S M → M
    # RC6 polarity: 0 = space→mark. [0, 0] = S M | S M → idle dropped → M, S, M
    assert _manchester([0, 0], 100, one_space_first=False) == [100, 100, 100]


# --- the databases ------------------------------------------------------------------

def test_timings_to_bytes_clamps_to_uint16():
    assert timings_to_bytes([70000, 5]) == b"\xff\xff\x00\x05"


def test_unknown_protocol_returns_none():
    assert encode_parsed({"name": "x", "protocol": "Bogus", "address": "00", "command": "00"}) is None


def test_every_brand_entry_is_encodable():
    """No entry of the brands database is silently dropped any more."""
    path = _DATA / "tvbgone_brands.ir"
    names = re.findall(r"^name: (.+)$", path.read_text(), re.M)
    parsed = {c["name"] for c in parse_ir_file(path)}
    assert [n for n in names if n not in parsed] == []


def test_every_parsed_entry_has_valid_wire_shape():
    """Every `type: parsed` entry encodes to an odd, zero-free waveform within the kernel limit."""
    text = (_DATA / "tvbgone_brands.ir").read_text()
    checked = 0
    for block in re.split(r"^#\s*$", text, flags=re.M):
        if "type: parsed" not in block:
            continue
        fields = dict(re.findall(r"^(\w+): (.+)$", block, re.M))
        entry = encode_parsed(fields)
        assert entry is not None, fields["name"]
        t = _timings(entry)
        _assert_wire_shape(t)
        assert len(t) <= 1024, fields["name"]
        checked += 1
    assert checked > 1000


# --- long gaps and duty cycle ------------------------------------------------------------

def test_split_long_gaps_keeps_exact_gap():
    timings = [9000, 4500, 560, 75190, 9000, 2250, 560]
    parts = split_long_gaps(timings)
    assert parts == [(timings_to_bytes([9000, 4500, 560]), 75190), (timings_to_bytes([9000, 2250, 560]), 0)]


def test_split_long_gaps_none_when_everything_fits():
    assert split_long_gaps([9000, 4500, 560, 65535, 9000]) is None


def test_split_long_gaps_ignores_a_trailing_gap():
    assert split_long_gaps([9000, 4500, 560, 90000]) is None


def test_parser_exposes_duty_and_parts_for_raw(tmp_path):
    f = tmp_path / "x.ir"
    f.write_text("name: A_000\ntype: raw\nfrequency: 38000\nduty_cycle: 0.330000\n"
                 "data: 9000 4500 560 75190 9000 2250 560\n#\n"
                 "name: A_001\ntype: raw\nfrequency: 38000\ndata: 9000 4500 560\n")
    a, b = parse_ir_file(f)
    assert a["duty"] == 0.33 and len(a["parts"]) == 2
    assert "duty" not in b and "parts" not in b


def test_parsed_codes_carry_flipper_duty():
    assert _parsed("NEC", "04 00 00 00", "08 00 00 00")["duty"] == 0.33


# --- exact vectors from the Flipper Zero firmware unit tests ------------------------
# (applications/debug/unit_tests/resources/unit_tests/infrared/*.irtest, encoder_input/
# encoder_expected pairs: first frame of the first message, leading silence removed).

_FLIPPER_VECTORS = [
    ('RC5', '13 00 00 00', '11 00 00 00', [888, 888, 1776, 1776, 1776, 888, 888, 1776, 888, 888, 1776, 1776, 1776, 888, 888, 888, 888, 1776, 888]),  # test_rc5.irtest
    ('RC5X', '13 00 00 00', '10 00 00 00', [1776, 888, 888, 1776, 1776, 888, 888, 1776, 888, 888, 1776, 1776, 1776, 888, 888, 888, 888, 888, 888]),  # test_rc5x.irtest
    ('RC6', '93 00 00 00', 'A0 00 00 00', [2666, 889, 444, 888, 444, 444, 444, 444, 444, 888, 1332, 888, 444, 444, 888, 888, 444, 444, 888, 444, 444, 444, 444, 888, 888, 888, 444, 444, 444, 444, 444, 444, 444, 444, 444]),  # test_rc6.irtest
    ('SIRC', '0A 00 00 00', '55 00 00 00', [2400, 600, 1200, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 600]),  # test_sirc.irtest
    ('SIRC15', '7D 00 00 00', '53 00 00 00', [2400, 600, 1200, 600, 1200, 600, 600, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 600, 18600, 2400, 600, 1200, 600, 1200, 600, 600, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 600, 18600, 2400, 600, 1200, 600, 1200, 600, 600, 600, 600, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 600, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 1200, 600, 600]),  # test_sirc.irtest
]


@pytest.mark.parametrize("protocol,address,command,expected", _FLIPPER_VECTORS)
def test_matches_flipper_unit_test_vector(protocol, address, command, expected):
    t = _timings(_parsed(protocol, address, command))[:len(expected)]
    # Flipper keeps a trailing idle half-bit for Manchester frames; we end on the last mark.
    assert t == expected or t == expected[:-1] or t[:-1] == expected
