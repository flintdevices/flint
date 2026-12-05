"""RealLoraHAL bring-up tests — no hardware, injects SP1 mocks + fake spidev/smbus2.

Regression coverage for four real-hardware gaps found 2026-12-05 (ADR-0031):

1. RealLoraHAL talked to the PI4IOE antenna switch over I2C before enabling
   EXT5V, so the switch (and the whole Cap-LoRa-1262 rail) had no power —
   confirmed on a real CardputerZero as an `OSError: [Errno 5] Input/output
   error` on the I2C write.
2. RealLoraHAL used `RPi.GPIO` for rst_pin/busy_pin, whose `lgpio` backend on
   this kernel creates a `.lgd-nfy<N>` notify-pipe file in the process's cwd
   — `/opt/flint`, root-owned, unwritable by the unprivileged `pi` flint runs
   as — raising `FileNotFoundError` on every real attempt. Ported to the
   same `LinuxGpio` (libgpiod) adapter RF/NFC already use.
3. `_get_irq()`/the RX buffer-status/payload/packet-status reads were all
   off by one byte (treated the discarded command-phase byte as the first
   data byte), so GetIrqStatus always missed the low byte entirely — TX_DONE
   (bit 0) and RX_DONE (bit 1) live there.
4. The crystal this module uses is a TCXO (needs `SetDIO3AsTCXOCtrl`, else
   `GetDeviceErrors` reports `XOSC_START_ERR`), and `SetDioIrqParams` was
   never called at all — on the SX126x, `GetIrqStatus` only ever reports
   bits enabled in that mask (default: none). Together these meant the chip
   silently transmitted successfully (confirmed via `GetStatus`'s ChipMode
   field cycling TX -> STBY_RC on schedule) while `_wait_irq_flag` could
   never see it, regardless of fix 3.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import sys
import types

import pytest

from flint.hal.boards.profile import LoraPins, GpsPins
from flint.hal.mock.ext5v import MockExt5vPower
from flint.hal.mock.linux_gpio import MockLinuxGpio
from flint.hal.real.lora import RealLoraHAL

_LORA_PINS = LoraPins(
    spi_bus=0, spi_dev=1, nss_pin=-1, rst_pin=26, irq_pin=23, busy_pin=22,
    i2c_bus=1, spi_mode=0, power_strategy="lora", ext5v=True, i2c_addr=0x43,
)
_GPS_PINS = GpsPins(uart_port="/dev/ttyS1", uart_baud=115200)


class FakeSmbus:
    def __init__(self, bus: int) -> None:
        self.bus = bus
        self.writes: list[tuple[int, int, int]] = []

    def write_byte_data(self, addr: int, reg: int, value: int) -> None:
        self.writes.append((addr, reg, value))


class FakeSx1262Spi:
    """Emulates the SX126x command framing closely enough to catch the
    off-by-one bug fixed 2026-12-05: every multi-byte "read" opcode's
    command phase (opcode + its own input params, incl. a trailing NOP)
    echoes garbage, and only the bytes clocked *after* that carry real
    data — confirmed against the Semtech reference driver's
    sx126x_hal_read() split (command bytes written and discarded, then
    `data_length` more bytes clocked to fill the output)."""

    def __init__(self) -> None:
        self.opened_with: tuple[int, int] | None = None
        self.mode = -1
        self.max_speed_hz = -1
        self.irq_status = 0x0000
        self.rx_payload = b""
        self.rssi_pkt_raw = 0
        self.snr_pkt_raw = 0
        self.commands: list[list[int]] = []

    def open(self, bus: int, device: int) -> None:
        self.opened_with = (bus, device)

    def xfer2(self, data: list[int]) -> list[int]:
        self.commands.append(list(data))
        opcode = data[0]
        out = [0x00] * len(data)
        if opcode == 0x12:  # GetIrqStatus: cmd=[op,NOP], data=[hi,lo]
            if len(out) > 2:
                out[2] = (self.irq_status >> 8) & 0xFF
            if len(out) > 3:
                out[3] = self.irq_status & 0xFF
        elif opcode == 0x13:  # GetRxBufferStatus: cmd=[op,NOP], data=[len,off]
            if len(out) > 2:
                out[2] = len(self.rx_payload)
            if len(out) > 3:
                out[3] = 0
        elif opcode == 0x1E:  # ReadBuffer: cmd=[op,offset,NOP], data=payload
            for i, b in enumerate(self.rx_payload):
                if 3 + i < len(out):
                    out[3 + i] = b
        elif opcode == 0x14:  # GetPacketStatus: cmd=[op,NOP], data=[rssi,snr,sig]
            if len(out) > 2:
                out[2] = self.rssi_pkt_raw
            if len(out) > 3:
                out[3] = self.snr_pkt_raw
        return out


@pytest.fixture
def fake_hw(monkeypatch):
    fake_spidev = types.ModuleType("spidev")
    fake_spi = FakeSx1262Spi()
    fake_spidev.SpiDev = lambda: fake_spi

    smbus_instances: list[FakeSmbus] = []
    fake_smbus2 = types.ModuleType("smbus2")
    fake_smbus2.SMBus = lambda bus: smbus_instances.append(FakeSmbus(bus)) or smbus_instances[-1]

    monkeypatch.setitem(sys.modules, "spidev", fake_spidev)
    monkeypatch.setitem(sys.modules, "smbus2", fake_smbus2)

    # RealLoraHAL must never import RPi.GPIO (see module docstring) — fail
    # loudly if it regresses to doing so.
    monkeypatch.delitem(sys.modules, "RPi.GPIO", raising=False)
    monkeypatch.delitem(sys.modules, "RPi", raising=False)

    return types.SimpleNamespace(spi=fake_spi, smbus_instances=smbus_instances)


def _make_hal() -> tuple[RealLoraHAL, MockExt5vPower, MockLinuxGpio]:
    ext5v = MockExt5vPower()
    gpio = MockLinuxGpio()
    hal = RealLoraHAL(pins=_LORA_PINS, gps_pins=_GPS_PINS, gpio=gpio, ext5v=ext5v)
    return hal, ext5v, gpio


def test_ensure_hw_enables_ext5v_before_i2c_write(fake_hw):
    """The real bug: PI4IOE write happened with EXT5V still off."""
    hal, ext5v, _ = _make_hal()
    assert not ext5v.is_enabled()

    hal._ensure_hw()

    assert ext5v.is_enabled()
    [bus] = fake_hw.smbus_instances
    assert bus.writes == [(0x43, 0x05, 0x01)]


def test_ensure_hw_is_idempotent(fake_hw):
    hal, _, _ = _make_hal()
    hal._ensure_hw()
    hal._ensure_hw()
    assert len(fake_hw.smbus_instances) == 1


def test_ensure_hw_uses_linux_gpio_for_reset_not_rpi_gpio(fake_hw):
    """The real bug: RPi.GPIO's lgpio backend can't create its notify pipe
    in flint's (unwritable) cwd. rst_pin must go through the shared
    LinuxGpio adapter instead — never import RPi.GPIO."""
    hal, _, gpio = _make_hal()

    hal._ensure_hw()

    assert "RPi.GPIO" not in sys.modules
    # reset pulses rst_pin low then high
    assert (26, False) in gpio.history
    assert gpio.get_value(26) is True


def test_gps_read_enables_ext5v_even_without_lora_radio_use(fake_hw, monkeypatch):
    """GPS lives on the same Cap-LoRa-1262 rail; reading a fix must not
    require the user to have opened the LoRa Radio tool first."""
    hal, ext5v, _ = _make_hal()

    class _NoFixSerial:
        def __init__(self, *a, **kw) -> None:
            pass

        def readline(self) -> bytes:
            return b""

        def close(self) -> None:
            pass

    fake_serial = types.ModuleType("serial")
    fake_serial.Serial = _NoFixSerial
    monkeypatch.setitem(sys.modules, "serial", fake_serial)

    assert not ext5v.is_enabled()
    hal.gps_read(timeout_s=0.01)
    assert ext5v.is_enabled()


def test_ensure_hw_configures_tcxo_and_irq_mask(fake_hw):
    """Regression for gap 4: without SetDIO3AsTCXOCtrl and SetDioIrqParams,
    the real chip transmitted/received fine but GetIrqStatus always read
    0x0000, so every send()/receive() timed out regardless of the byte-
    offset fix in _get_irq()."""
    hal, _, _ = _make_hal()

    hal._ensure_hw()

    opcodes = [cmd[0] for cmd in fake_hw.spi.commands]
    assert 0x97 in opcodes  # SetDIO3AsTCXOCtrl
    assert 0x89 in opcodes  # Calibrate
    irq_mask_cmds = [cmd for cmd in fake_hw.spi.commands if cmd[0] == 0x08]
    assert len(irq_mask_cmds) == 1
    _, mask_hi, mask_lo, dio1_hi, dio1_lo, *_ = irq_mask_cmds[0]
    assert (mask_hi << 8) | mask_lo == 0x0001 | 0x0002 | 0x0200 | 0x0040
    assert (dio1_hi << 8) | dio1_lo == (mask_hi << 8) | mask_lo


def test_send_detects_tx_done_irq(fake_hw):
    """Regression for the real-hardware 'LoRa TX timeout': _get_irq() read
    the Status byte as the IRQ high byte and never looked at the low byte
    at all, so _IRQ_TX_DONE (bit 0 of the low byte) could never be seen —
    confirmed 2026-12-05 after bring-up fixes got send() this far for the
    first time."""
    hal, _, _ = _make_hal()
    hal.configure(915.0)
    fake_hw.spi.irq_status = 0x0001  # _IRQ_TX_DONE

    hal.send(b"FLINT")  # must not raise TimeoutError


def test_send_times_out_without_tx_done_irq(fake_hw):
    hal, _, _ = _make_hal()
    hal.configure(915.0)
    fake_hw.spi.irq_status = 0x0000

    with pytest.raises(TimeoutError):
        hal.send(b"FLINT")


def test_receive_parses_payload_and_signal_quality(fake_hw):
    """Regression for the same off-by-one in GetRxBufferStatus, ReadBuffer
    and GetPacketStatus parsing."""
    hal, _, _ = _make_hal()
    hal.configure(915.0)
    fake_hw.spi.irq_status = 0x0002  # _IRQ_RX_DONE
    fake_hw.spi.rx_payload = b"FLINT"
    fake_hw.spi.rssi_pkt_raw = 40    # -> -20 dBm
    fake_hw.spi.snr_pkt_raw = 20     # -> 5.0 dB

    pkt = hal.receive(timeout_s=1.0)

    assert pkt is not None
    assert pkt["payload"] == b"FLINT"
    assert pkt["rssi"] == -20
    assert pkt["snr"] == 5.0
