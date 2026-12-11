"""Scher-Khan (decode-only PWM, no cipher) tests (issue #274, ProtoPirate
port).

There is no real encoder in the origin firmware (same situation as
ford_v3.py/fiat_v2.py), so these tests build raw PWM signal strings
directly: a `2*te_short` preamble pulse, two header HIGH/LOW pairs, a
`te_short` start bit, then one HIGH/LOW pulse pair per data bit
(both halves near `te_short` for 0, both near `te_long` for 1), and a
`>= 2*te_delta + te_long` HIGH stop pulse.
"""
from tools.rf.subghz_protocols.scher_khan import decode_scher_khan

_TE_SHORT = 750
_TE_LONG = 1100


def _bits_of_int(value: int, width: int) -> list[int]:
    return [(value >> (width - 1 - i)) & 1 for i in range(width)]


def _build_signal(bits: list[int]) -> str:
    parts: list[tuple[bool, int]] = [(True, _TE_SHORT * 2)]

    for _ in range(2):
        parts.append((True, _TE_SHORT * 2))
        parts.append((False, _TE_SHORT * 2))

    parts.append((True, _TE_SHORT))
    parts.append((False, _TE_SHORT))

    for bit in bits:
        duration = _TE_LONG if bit else _TE_SHORT
        parts.append((True, duration))
        parts.append((False, duration))

    parts.append((True, 1500))  # stop marker: >= 2*160 + 1100 = 1420

    return " ".join(str(d if level else -d) for level, d in parts)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_scher_khan("") is None
    assert decode_scher_khan("1 2 3") is None
    assert decode_scher_khan("not durations") is None


def test_rejects_pure_noise():
    noise = " ".join(str(v) for v in [300, -400, 500, -600, 125, -125] * 20)
    assert decode_scher_khan(noise) is None


def test_decodes_a_51_bit_dynamic_frame():
    serial_high = 0x15
    serial_low = 0xA
    button = 0x5
    counter = 0x1234
    data = (serial_high << 28) | (button << 24) | (serial_low << 20) | counter

    decoded = decode_scher_khan(_build_signal(_bits_of_int(data, 50)))
    assert decoded is not None
    assert decoded["protocol"] == "Scher-Khan"
    assert decoded["bit_len"] == 51
    assert decoded["variant"] == "MAGIC CODE, Dynamic"
    assert decoded["serial"] == (serial_high << 4) | serial_low
    assert decoded["button"] == button
    assert decoded["counter"] == counter
    assert decoded["encrypted"] is False


def test_decodes_a_35_bit_static_frame():
    data = 0x1234567
    decoded = decode_scher_khan(_build_signal(_bits_of_int(data, 34)))
    assert decoded is not None
    assert decoded["bit_len"] == 35
    assert decoded["variant"] == "MAGIC CODE, Static"
    assert decoded["serial"] == 0
    assert decoded["button"] == 0
    assert decoded["counter"] == 0


def test_rejects_frame_shorter_than_min_bit_count():
    decoded = decode_scher_khan(_build_signal(_bits_of_int(0x1, 10)))
    assert decoded is None


def test_decode_scans_past_leading_noise():
    data = 0xABCDEF
    noisy = "600 -600 " + _build_signal(_bits_of_int(data, 34))
    decoded = decode_scher_khan(noisy)
    assert decoded is not None
    assert decoded["bit_len"] == 35


def test_decode_rejects_a_truncated_frame():
    data = 0xABCDEF
    full = _build_signal(_bits_of_int(data, 34))
    parts = full.split(" ")
    truncated = " ".join(parts[: len(parts) // 2])
    assert decode_scher_khan(truncated) is None
