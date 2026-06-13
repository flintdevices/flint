import os

os.environ["FLINT_MOCK_HAL"] = "1"

import inspect

from flint.hal.base import FlintHAL
from flint.hal.factory import get_hal


def test_bt_ble_adv_once_on_base():
    assert hasattr(FlintHAL, "bt_ble_adv_once")
    is_abstract = getattr(inspect.getattr_static(FlintHAL, "bt_ble_adv_once"), "__isabstractmethod__", False)
    assert is_abstract


def test_mock_bt_ble_adv_once_does_not_raise():
    hal = get_hal()
    hal.bt_ble_adv_once(bytes(16))


def test_mock_bt_ble_adv_once_connectable_does_not_raise():
    hal = get_hal()
    hal.bt_ble_adv_once(bytes(16), connectable=True)


def test_mock_bt_ble_adv_once_empty_payload():
    hal = get_hal()
    hal.bt_ble_adv_once(b"")


def test_mock_bt_ble_adv_once_max_payload():
    hal = get_hal()
    hal.bt_ble_adv_once(bytes(31))
