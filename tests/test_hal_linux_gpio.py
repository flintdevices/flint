"""SP1: libgpiod-backed GPIO adapter (LinuxGpio) + mock.

The Cap accessories drive control lines (POWER_EN, RST) and wait on
interrupt lines (NFC IRQ, SX1262 BUSY/DIO1) over /dev/gpiochip0 using
libgpiod v2. This adapter is the GPIO primitive; the real one wraps
`gpiod` 2.2.0, the mock keeps deterministic in-memory state.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.ports import LinuxGpioPort


def test_mock_satisfies_port():
    assert isinstance(MockLinuxGpio(), LinuxGpioPort)


def test_output_line_holds_value():
    g = MockLinuxGpio()
    g.request_output(26, True)
    assert g.get_value(26) is True
    g.set_value(26, False)
    assert g.get_value(26) is False


def test_input_line_reads_scripted_value():
    g = MockLinuxGpio()
    g.request_input(23)
    g.set_input(23, True)  # mock-only helper
    assert g.get_value(23) is True


def test_wait_edge_false_on_timeout():
    g = MockLinuxGpio()
    g.request_input(23, edge="rising")
    assert g.wait_edge(23, timeout_s=0.0) is False


def test_wait_edge_true_when_edge_queued():
    g = MockLinuxGpio()
    g.request_input(23, edge="rising")
    g.push_edge(23)  # mock-only helper
    assert g.wait_edge(23, timeout_s=0.0) is True


def test_release_then_reuse_offset():
    g = MockLinuxGpio()
    g.request_output(26, True)
    g.release(26)
    # After release the offset can be requested again in a new direction.
    g.request_input(26)
    assert g.get_value(26) is False


def test_close_is_idempotent():
    g = MockLinuxGpio()
    g.request_output(26, True)
    g.close()
    g.close()  # must not raise


def test_real_adapter_imports_without_hardware():
    # Importing the real adapter and constructing it must not touch hardware
    # (gpiod is imported lazily on first line request).
    from flint.hal.real.linux_gpio import LinuxGpio

    dev = LinuxGpio("/dev/gpiochip0")
    assert isinstance(dev, LinuxGpioPort)
