"""Tests for flint.hal.assembly's capability construction (mock_caps, build_real_caps)."""
from flint.hal.assembly import mock_caps, build_real_caps
from flint.hal.boards import select_board
from flint.config import TARGET_FLIPPERONE, TARGET_CARDPUTER


def test_mock_caps_carries_action_slot_fields_for_flipper():
    caps = mock_caps(TARGET_FLIPPERONE)
    assert caps.action_slot_centers == (49, 105, 161, 217)
    assert caps.action_slot_key_labels == ("", "", "", "")
    assert caps.soft_key_count == 4
    assert caps.has_dpad is True


def test_mock_caps_carries_action_slot_fields_for_cardputer():
    caps = mock_caps(TARGET_CARDPUTER)
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)
    assert caps.action_slot_key_labels == ("4", "5", "6", "7", "8")
    assert caps.soft_key_count == 5


def test_build_real_caps_carries_action_slot_fields():
    profile = select_board(TARGET_FLIPPERONE)
    caps = build_real_caps(profile)
    assert caps.action_slot_centers == (49, 105, 161, 217)
    assert caps.action_slot_key_labels == ("", "", "", "")
