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


def test_eink_display_uses_injected_transport():
    from flint.display.eink_display import EinkDisplay
    from flint.hal.capabilities import DeviceCapabilities, PixelFormat
    from PIL import Image

    t = MockSpiGpio()
    caps = DeviceCapabilities(
        has_keyboard=False, display_width=250, display_height=122,
        pixel_format=PixelFormat.MONO1BIT, display_refresh_interval_ms=0,
    )
    disp = EinkDisplay(caps, transport=t)
    disp.show(Image.new("RGB", (250, 122), (255, 255, 255)))
    assert t.written, "EinkDisplay must drive the injected SPI transport"
