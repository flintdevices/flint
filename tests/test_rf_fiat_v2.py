"""Fiat V2 (decode-only, no cipher) tests (issue #258, ProtoPirate port).

There is no real encoder in the origin firmware and no
encode_with_key_fiat_v2 in this port (see the module's own docstring),
so these tests build raw signal strings directly from known raw bytes
(the inverse of the module's own cell-decoding logic) rather than
round-tripping through an encoder.
"""
from tools.rf.subghz_protocols.fiat_v2 import decode_fiat_v2

_TE_SHORT = 210
_TE_LONG = 420


def _bits_of(raw: bytes, bit_count: int) -> list[int]:
    bits = []
    for bit_index in range(bit_count):
        byte = raw[bit_index >> 3]
        bits.append((byte >> (7 - (bit_index & 7))) & 1)
    return bits


def _signal_from_raw(raw: bytes) -> str:
    """Inverse of _Decoder._decode_window: each logical bit becomes two
    cells (1 -> [1, 0], 0 -> [0, 1]), then adjacent same-level cells are
    run-length-merged into short (1 cell) or long (2 cells) pulses --
    the exact reverse of fiat_v2.c's push_cell/try_decode_window.
    """
    cells: list[int] = []
    for bit in _bits_of(raw, len(raw) * 8):
        if bit:
            cells += [1, 0]
        else:
            cells += [0, 1]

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

    return " ".join(str(d if lvl else -d) for lvl, d in pulses)


def _build_raw(uid: int, button: int, counter: int, hop: int, *, fca: bool) -> bytes:
    raw = bytearray(14)
    raw[0] = 0x00
    raw[1] = 0x01
    raw[2] = (uid >> 24) & 0xFF
    raw[3] = (uid >> 16) & 0xFF
    raw[4] = (uid >> 8) & 0xFF
    raw[5] = uid & 0xFF
    raw[7] = button & 0xFF

    if fca:
        raw[6] = 0xD0
        raw_cnt = (~counter) & 0x3FFF
        raw[8] = (raw_cnt >> 6) & 0xFF
        raw[9] = ((raw_cnt & 0x3F) << 2) & 0xFF
        raw[10] = (hop >> 24) & 0xFF
        raw[11] = (hop >> 16) & 0xFF
        raw[12] = (hop >> 8) & 0xFF
        raw[13] = hop & 0xFF
    else:
        raw[6] = 0x50  # any non-0xD0-high-nibble value
        raw_cnt = (~counter) & 0x7FF
        raw[7] = (raw[7] & 0xC0) | ((raw_cnt >> 5) & 0x3F)
        raw[8] = ((raw_cnt & 0x1F) << 3) & 0xFF
        raw[9] = (hop >> 24) & 0xFF
        raw[10] = (hop >> 16) & 0xFF
        raw[11] = (hop >> 8) & 0xFF
        raw[12] = hop & 0xFF
    return bytes(raw)


def test_decode_rejects_empty_and_garbage_data():
    assert decode_fiat_v2("") is None
    assert decode_fiat_v2("1 2 3") is None
    assert decode_fiat_v2("not durations") is None


def test_decode_rejects_pure_noise():
    noise = " ".join(str(v) for v in [300, -400, 500, -600, 125, -125] * 20)
    assert decode_fiat_v2(noise) is None


def test_decodes_a_non_fca_frame():
    raw = _build_raw(uid=0x11223344, button=(3 << 6) | 0x05, counter=0x123, hop=0xAABBCCDD, fca=False)
    decoded = decode_fiat_v2(_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["protocol"] == "Fiat V2"
    assert decoded["serial"] == 0x11223344
    assert decoded["counter"] == 0x123
    assert decoded["hop"] == 0xAABBCCDD
    assert decoded["button_name"] == "Unlock"
    assert decoded["fca"] is False
    assert decoded["bit_len"] == 112
    assert decoded["encrypted"] is False


def test_decodes_an_fca_frame():
    raw = _build_raw(uid=0xDEADBEEF, button=(2 << 6) | 0x01, counter=0x2AAA, hop=0x12345678, fca=True)
    decoded = decode_fiat_v2(_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["serial"] == 0xDEADBEEF
    assert decoded["counter"] == 0x2AAA
    assert decoded["hop"] == 0x12345678
    assert decoded["button_name"] == "Lock"
    assert decoded["fca"] is True


def test_decodes_trunk_button():
    raw = _build_raw(uid=0x01020304, button=(1 << 6), counter=1, hop=1, fca=False)
    decoded = decode_fiat_v2(_signal_from_raw(raw))
    assert decoded is not None
    assert decoded["button_name"] == "Trunk"


def test_decode_rejects_an_invalid_button_selector():
    raw = _build_raw(uid=0x01020304, button=(0 << 6), counter=1, hop=1, fca=False)
    assert decode_fiat_v2(_signal_from_raw(raw)) is None


def test_decode_rejects_an_all_zero_uid():
    raw = _build_raw(uid=0x00000000, button=(3 << 6), counter=1, hop=1, fca=False)
    assert decode_fiat_v2(_signal_from_raw(raw)) is None


def test_decode_rejects_an_all_ones_uid():
    raw = _build_raw(uid=0xFFFFFFFF, button=(3 << 6), counter=1, hop=1, fca=False)
    assert decode_fiat_v2(_signal_from_raw(raw)) is None


def test_decode_scans_past_leading_noise():
    raw = _build_raw(uid=0x55667788, button=(2 << 6), counter=7, hop=0x42, fca=False)
    noisy = "600 -600 " + _signal_from_raw(raw)
    decoded = decode_fiat_v2(noisy)
    assert decoded is not None
    assert decoded["serial"] == 0x55667788


def test_decode_rejects_a_truncated_frame():
    raw = _build_raw(uid=0x0A0B0C0D, button=(3 << 6), counter=1, hop=1, fca=False)
    full = _signal_from_raw(raw)
    parts = full.split(" ")
    truncated = " ".join(parts[: len(parts) // 2])
    assert decode_fiat_v2(truncated) is None
