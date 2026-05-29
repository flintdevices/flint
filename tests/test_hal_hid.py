import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import pytest
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


@pytest.fixture
def hal():
    return get_hal()


def test_hid_inject_on_base_is_abstract():
    assert hasattr(FlintHAL, "hid_inject")
    assert getattr(
        inspect.getattr_static(FlintHAL, "hid_inject"), "__isabstractmethod__", False
    )


def test_mock_hid_inject_returns_none(hal):
    result = hal.hid_inject("STRING Hello World\n")
    assert result is None


def test_mock_hid_inject_with_layout(hal):
    result = hal.hid_inject("STRING Hello\n", layout="us")
    assert result is None


def test_mock_hid_inject_non_default_layout(hal):
    # Non-us layout must also be accepted without raising
    result = hal.hid_inject("STRING Olá\n", layout="br")
    assert result is None


def test_mock_hid_inject_empty_script(hal):
    # Empty script is a no-op, must not raise
    result = hal.hid_inject("")
    assert result is None


def test_mock_hid_inject_multiline_script(hal):
    script = "DELAY 500\nSTRING Hello\nENTER\n"
    result = hal.hid_inject(script)
    assert result is None
