"""Tests for IR protocol encoders — validates Manchester encoding correctness."""
from tools.ir._encoders import _manchester, _encode_rc5, _encode_rc6


def test_manchester_bit1_differs_from_bit0():
    unit = 889
    t1 = _manchester([1], unit)
    t0 = _manchester([0], unit)
    assert t1 != t0, "bit 1 and bit 0 must produce different timings"


def test_manchester_all_ones_not_all_zeros():
    unit = 889
    ones = _manchester([1, 1, 1], unit)
    zeros = _manchester([0, 0, 0], unit)
    assert ones != zeros


def test_manchester_bit1_total_duration():
    unit = 889
    t = _manchester([1], unit)
    assert sum(t) == 2 * unit, "total duration must equal 2×unit per bit"


def test_manchester_bit0_total_duration():
    unit = 889
    t = _manchester([0], unit)
    assert sum(t) == 2 * unit


def test_manchester_merges_adjacent_same_polarity():
    # bit 1 = S,M and bit 0 = M,S → sequence S,M,M,S → adjacent M-halves merge into 2×unit
    unit = 889
    t = _manchester([1, 0], unit)
    assert sum(t) == 4 * unit
    # The 2×unit merged mark must appear somewhere in the output
    assert 2 * unit in t, f"expected a merged 2×unit pulse, got {t}"


def test_rc5_frame_has_correct_total_bits():
    # RC5 frame = 14 bits (3 start + 5 addr + 6 cmd), each 2 half-bits = 28 half-units total
    unit = 889
    timings = _encode_rc5(0x00, 0x00)
    assert sum(timings) == 14 * 2 * unit


def test_rc5_different_commands_differ():
    t_vol_up = _encode_rc5(0x10, 0x10)
    t_vol_dn = _encode_rc5(0x10, 0x11)
    assert t_vol_up != t_vol_dn


def test_rc6_has_leader_plus_bits():
    timings = _encode_rc6(0x00, 0x00)
    # Leader = [2666, 889] = 3555 µs; remaining bits = 21 bits × 2 half-bits × 444
    leader_sum = 2666 + 889
    assert sum(timings) > leader_sum


def test_encode_rc5_returns_nonempty_list():
    assert _encode_rc5(0x10, 0x0C)  # TV address=16, cmd=12


def test_encode_rc6_returns_nonempty_list():
    assert _encode_rc6(0x00, 0x0C)
