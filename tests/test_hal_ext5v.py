"""SP1: EXT5V power rail control via the `ext_5v_out` LED class.

Shared by the CC1101/NFC and LoRa caps. On the CardputerZero the sysfs
attribute `/sys/class/leds/ext_5v_out/brightness` is group-gpio writable, so
`pi` can enable EXT5V without sudo. The real adapter is plain sysfs file I/O,
tested here against a temp file; the mock is in-memory.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.ports import Ext5vPort


def test_mock_satisfies_port():
    assert isinstance(MockExt5vPower(), Ext5vPort)


def test_mock_enable_disable_cycle():
    p = MockExt5vPower()
    assert p.is_enabled() is False
    p.enable()
    assert p.is_enabled() is True
    p.disable()
    assert p.is_enabled() is False


def test_mock_enable_idempotent():
    p = MockExt5vPower()
    p.enable()
    p.enable()
    assert p.is_enabled() is True


def test_real_reads_and_writes_brightness(tmp_path):
    from flint.hal.real.ext5v import Ext5vPower

    path = tmp_path / "brightness"
    path.write_text("0")
    p = Ext5vPower(brightness_path=str(path))

    assert p.is_enabled() is False
    p.enable()
    assert path.read_text().strip() == "1"
    assert p.is_enabled() is True
    p.disable()
    assert path.read_text().strip() == "0"


def test_real_enable_leaves_system_owned_state(tmp_path):
    # Already enabled by the system → enable() must not rewrite/disturb it.
    from flint.hal.real.ext5v import Ext5vPower

    path = tmp_path / "brightness"
    path.write_text("1")
    p = Ext5vPower(brightness_path=str(path))
    p.enable()
    assert p.is_enabled() is True
