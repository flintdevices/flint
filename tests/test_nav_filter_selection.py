"""Tests for flint.main's board-aware nav-filter selection."""
from flint.main import select_nav_filter
from flint.config import TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_RPI3B, TARGET_FLIPPERONE
from flint.input.cardputer_nav_filter import CardputerNavFilter
from flint.input.flipper_nav_filter import FlipperNavFilter


class _FakeInput:
    def get_key(self):
        return None


def test_cardputer_and_emulator_and_rpi3b_get_cardputer_filter():
    for target in (TARGET_CARDPUTER, TARGET_EMULATOR, TARGET_RPI3B):
        wrapped = select_nav_filter(target, _FakeInput(), lambda: False)
        assert isinstance(wrapped, CardputerNavFilter)


def test_flipperone_gets_flipper_filter():
    wrapped = select_nav_filter(TARGET_FLIPPERONE, _FakeInput(), lambda: False)
    assert isinstance(wrapped, FlipperNavFilter)
