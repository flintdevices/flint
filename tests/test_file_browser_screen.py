import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.nav_stack import NavStack


def test_flint_context_has_nav_field():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    assert ctx.nav is stack


def test_flint_context_nav_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.nav is None


from flint.input.keyboard_input import _PYGAME_KEY_MAP


def test_f1_maps_to_key1():
    try:
        import pygame
        assert _PYGAME_KEY_MAP[pygame.K_F1] == "KEY1"
        assert _PYGAME_KEY_MAP[pygame.K_F2] == "KEY2"
        assert _PYGAME_KEY_MAP[pygame.K_F3] == "KEY3"
        assert _PYGAME_KEY_MAP[pygame.K_F4] == "KEY4"
        assert _PYGAME_KEY_MAP[pygame.K_F5] == "KEY5"
    except ImportError:
        import pytest
        pytest.skip("pygame not available")
