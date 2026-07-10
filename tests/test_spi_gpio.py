"""MockSpiGpio transport behaviour."""
import os

os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.mock.spi_gpio import MockSpiGpio
from flint.hal.ports import SpiPort, GpioPort


def test_mock_transport_satisfies_ports():
    t = MockSpiGpio()
    assert isinstance(t, SpiPort)
    assert isinstance(t, GpioPort)


def test_mock_xfer_records_and_returns_zeros():
    t = MockSpiGpio()
    t.open(0, 0)
    out = t.xfer([0x12, 0x00])
    assert out == [0x00, 0x00]
    assert t.written == [[0x12, 0x00]]


def test_mock_gpio_roundtrip():
    t = MockSpiGpio()
    t.setup_output(17)
    t.write(17, True)
    assert t.pins[17] is True
    t.setup_input(24)
    assert t.read(24) is False
