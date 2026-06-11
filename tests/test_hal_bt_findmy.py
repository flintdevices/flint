import inspect
import os

os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.base import FlintHAL
from flint.hal.factory import get_hal


def test_bt_findmy_advertise_on_base():
    assert hasattr(FlintHAL, "bt_findmy_advertise")
    assert getattr(
        inspect.getattr_static(FlintHAL, "bt_findmy_advertise"),
        "__isabstractmethod__",
        False,
    )


def test_bt_findmy_stop_on_base():
    assert hasattr(FlintHAL, "bt_findmy_stop")
    assert getattr(
        inspect.getattr_static(FlintHAL, "bt_findmy_stop"),
        "__isabstractmethod__",
        False,
    )


def test_mock_bt_findmy_advertise_does_not_raise():
    hal = get_hal()
    payload = bytes(31)
    hal.bt_findmy_advertise(payload, "C0:11:22:33:44:55", interval_ms=2000)


def test_mock_bt_findmy_stop_does_not_raise():
    hal = get_hal()
    hal.bt_findmy_stop()


def test_mock_bt_findmy_advertise_default_interval():
    hal = get_hal()
    payload = bytes(31)
    hal.bt_findmy_advertise(payload, "C0:11:22:33:44:55")
