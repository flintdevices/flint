"""Tests for per-board capability values (ADR-0022 follow-up: Flipper One)."""
from flint.hal.boards.cardputer import CARDPUTER_PROFILE
from flint.hal.boards.rpi3b import RPI3B_PROFILE
from flint.hal.boards.rpi3b_eink import RPI3B_EINK_PROFILE
from flint.hal.boards import select_board
from flint.config import TARGET_FLIPPERONE, TARGET_EMULATOR


def test_cardputer_has_five_slots_at_vendor_geometry():
    caps = CARDPUTER_PROFILE.capabilities
    assert caps.soft_key_count == 5
    assert caps.action_slot_centers == (49, 105, 161, 217, 273)
    assert caps.action_slot_key_labels == ("4", "5", "6", "7", "8")


def test_rpi3b_has_five_slots_too():
    caps = RPI3B_PROFILE.capabilities
    assert caps.soft_key_count == 5


def test_rpi3b_eink_has_five_slots_too():
    caps = RPI3B_EINK_PROFILE.capabilities
    assert caps.soft_key_count == 5


def test_emulator_mirrors_cardputer_slot_count():
    caps = select_board(TARGET_EMULATOR).capabilities
    assert caps.soft_key_count == 5


def test_flipper_one_has_four_slots_matching_cardputers_first_four():
    caps = select_board(TARGET_FLIPPERONE).capabilities
    assert caps.has_keyboard is False
    assert caps.has_dpad is True
    assert caps.soft_key_count == 4
    assert caps.action_slot_centers == (49, 105, 161, 217)


def test_flipper_one_has_no_printed_digit_on_its_slot_buttons():
    caps = select_board(TARGET_FLIPPERONE).capabilities
    assert caps.action_slot_key_labels == ("", "", "", "")
