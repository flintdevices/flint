"""SP1: pluggable per-cap power strategies composed from the Cap-Bus
primitives (LinuxGpio + Ext5vPower). Pure logic, tested against the mocks.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.ports import CapPowerStrategy
from flint.hal.real.cap_power import (
    Cc1101NfcPower,
    Ext5vOnlyPower,
    LoraPower,
    make_power_strategy,
)

POWER_EN = 26


def test_strategies_satisfy_port():
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    assert isinstance(Ext5vOnlyPower(ext5v), CapPowerStrategy)
    assert isinstance(Cc1101NfcPower(gpio, ext5v), CapPowerStrategy)
    assert isinstance(LoraPower(ext5v), CapPowerStrategy)


def test_ext5v_only_enable_disable():
    ext5v = MockExt5vPower()
    p = Ext5vOnlyPower(ext5v)
    p.enable()
    assert ext5v.is_enabled() is True
    p.disable(preserve_shared_bus=False)
    assert ext5v.is_enabled() is False


def test_ext5v_only_disable_preserves_shared_bus():
    ext5v = MockExt5vPower()
    p = Ext5vOnlyPower(ext5v)
    p.enable()
    p.disable(preserve_shared_bus=True)
    assert ext5v.is_enabled() is True


def test_cc1101_nfc_enable_drives_power_en_and_ext5v():
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    p = Cc1101NfcPower(gpio, ext5v, power_en_offset=POWER_EN)
    p.enable()
    assert ext5v.is_enabled() is True
    assert gpio.get_value(POWER_EN) is True


def test_cc1101_nfc_disable_retains_rail_for_shared_bus():
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    p = Cc1101NfcPower(gpio, ext5v, power_en_offset=POWER_EN)
    p.enable()
    p.disable(preserve_shared_bus=True)
    # GPIO26 gates the LCD rail too — must stay high when preserving.
    assert gpio.get_value(POWER_EN) is True
    assert ext5v.is_enabled() is True


def test_cc1101_nfc_disable_powers_down_when_not_preserving():
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    p = Cc1101NfcPower(gpio, ext5v, power_en_offset=POWER_EN)
    p.enable()
    p.disable(preserve_shared_bus=False)
    assert gpio.get_value(POWER_EN) is False
    assert ext5v.is_enabled() is False


def test_lora_power_uses_ext5v_and_optional_antenna():
    ext5v = MockExt5vPower()

    class _Antenna:
        def __init__(self):
            self.up = False

        def setup(self):
            self.up = True

        def teardown(self):
            self.up = False

    ant = _Antenna()
    p = LoraPower(ext5v, antenna=ant)
    p.enable()
    assert ext5v.is_enabled() is True
    assert ant.up is True
    p.disable(preserve_shared_bus=False)
    assert ant.up is False
    assert ext5v.is_enabled() is False


def test_factory_selects_strategy_by_kind():
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    assert isinstance(make_power_strategy("ext5v_only", gpio=gpio, ext5v=ext5v), Ext5vOnlyPower)
    assert isinstance(make_power_strategy("cc1101_nfc", gpio=gpio, ext5v=ext5v), Cc1101NfcPower)
    assert isinstance(make_power_strategy("lora", gpio=gpio, ext5v=ext5v), LoraPower)
