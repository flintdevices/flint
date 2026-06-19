from pixie.capabilities import Capabilities, MockCapabilities
from typing import runtime_checkable, Protocol


def test_mock_capabilities_defaults():
    caps = MockCapabilities()
    assert caps.has_keyboard is True
    assert caps.display_width == 320
    assert caps.display_height == 170


def test_mock_capabilities_custom():
    caps = MockCapabilities(has_keyboard=False, display_width=128, display_height=64)
    assert caps.has_keyboard is False
    assert caps.display_width == 128
    assert caps.display_height == 64


def test_mock_satisfies_protocol():
    caps: Capabilities = MockCapabilities()
    assert isinstance(caps.has_keyboard, bool)
    assert isinstance(caps.display_width, int)
    assert isinstance(caps.display_height, int)
