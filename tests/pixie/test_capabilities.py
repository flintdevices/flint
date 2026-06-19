from pixie.capabilities import Capabilities, MockCapabilities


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


def test_mock_capabilities_has_dpad_default_false():
    caps = MockCapabilities()
    assert caps.has_dpad is False


def test_mock_capabilities_has_soft_key_count_default_four():
    caps = MockCapabilities()
    assert caps.soft_key_count == 4


def test_mock_capabilities_dpad_true():
    caps = MockCapabilities(has_dpad=True, soft_key_count=0)
    assert caps.has_dpad is True
    assert caps.soft_key_count == 0
