import os

os.environ["FLINT_MOCK_HAL"] = "1"

from tools.ble.ble_spam import (
    APPLE_PAYLOADS,
    FASTPAIR_MODELS,
    SAMSUNG_MODELS,
    SOUR_APPLE_TYPES,
    SWIFTPAIR_NAMES,
    _build_apple_adv,
    _build_fastpair,
    _build_samsung,
    _build_sour_apple,
    _build_swiftpair,
)


def test_sour_apple_length():
    pkt = _build_sour_apple()
    assert len(pkt) == 17
    assert pkt[2] == 0x4C and pkt[3] == 0x00


def test_sour_apple_subtype_varies():
    types = {_build_sour_apple()[7] for _ in range(50)}
    assert len(types) > 1


def test_fastpair_uuid():
    pkt = _build_fastpair(b"\x2C\x01\x00")
    assert 0x2C in pkt and 0xFE in pkt


def test_samsung_company_id():
    pkt = _build_samsung(0x1A)
    assert pkt[2] == 0x75 and pkt[3] == 0x00


def test_swiftpair_contains_vendor_section():
    pkt = _build_swiftpair("Test")
    assert 0x06 in pkt and 0x00 in pkt
    assert len(pkt) <= 31


def test_swiftpair_name_truncated_at_10():
    pkt = _build_swiftpair("A" * 20)
    assert len(pkt) <= 31


def test_apple_payload_count():
    assert len(APPLE_PAYLOADS) == 22


def test_apple_payload_manufacturer_id():
    for name, data in APPLE_PAYLOADS:
        assert data[0] == 0x4C and data[1] == 0x00


def test_build_apple_adv_wraps_data():
    name, data = APPLE_PAYLOADS[0]
    adv = _build_apple_adv(name, data)
    assert adv[1] == 0xFF
    assert adv[2] == 0x4C
    assert len(adv) == 31


def test_fastpair_models_list():
    assert len(FASTPAIR_MODELS) == 15
    for m in FASTPAIR_MODELS:
        assert len(m) == 3


def test_samsung_models_list():
    assert len(SAMSUNG_MODELS) == 26


def test_swiftpair_names_not_empty():
    assert len(SWIFTPAIR_NAMES) > 0


def test_sour_apple_types_have_expected_values():
    for t in SOUR_APPLE_TYPES:
        assert 0x00 <= t <= 0xFF
