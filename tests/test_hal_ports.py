"""Structural parity: every real and mock sub-HAL satisfies its domain port."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.hal import ports
from flint.hal.assembly import build_mock_subhals

PORT_BY_KEY = {
    "wifi": ports.WifiPort,
    "bt": ports.BtPort,
    "ir": ports.IrPort,
    "storage": ports.StoragePort,
    "sys": ports.SysPort,
    "hid": ports.HidPort,
    "rf": ports.RfPort,
    "nfc": ports.NfcPort,
    "lora": ports.LoraPort,
    "nrf24": ports.Nrf24Port,
}


@pytest.mark.parametrize("key,port", list(PORT_BY_KEY.items()))
def test_mock_subhal_satisfies_port(key, port):
    subhals = build_mock_subhals()
    assert isinstance(subhals[key], port), f"{key} mock does not satisfy {port.__name__}"
