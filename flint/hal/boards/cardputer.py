"""BoardProfile for M5Stack CardputerZero / Cardputer-Adv."""
from flint.hal.boards.profile import BoardProfile, GpsPins, IrPins, RfPins, NfcPins, LoraPins
from flint.hal.cap_descriptor import CapOverlay
from flint.hal.capabilities import DeviceCapabilities, PixelFormat

CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=320,
        display_height=170,
        pixel_format=PixelFormat.RGB565,
        display_refresh_interval_ms=0,
        soft_key_count=5,
        # Onboard radio is a CYW43439 Wi-Fi/BT combo chip (ADR-0018, ADR-0033)
        # — BLE is a stock feature of that silicon, not board-specific wiring.
        has_ble=True,
    ),
    ir_pins=IrPins(tx_gpio=12, rx_gpio=13),  # dtoverlay=pwm-ir-tx,gpio_pin=12 / dtoverlay=gpio-ir,gpio_pin=13
    gps_pins=GpsPins(
        # ATGM336H UART: GPS TX→GPIO15 (host UART RX), GPS RX←GPIO13 (host UART TX).
        # Pin mapping confirmed from Cap-LoRa-1262 module silkscreen; the device
        # node was not (ADR-0007 left it an open question between /dev/ttyAMA0,
        # /dev/serial0 and /dev/ttyS1). Confirmed on real hardware 2026-12-05:
        # /dev/ttyS1 does not exist on this image, and live $GNGGA/$GNRMC NMEA
        # sentences were read off /dev/ttyS0 (== /dev/serial0).
        uart_port="/dev/ttyS0",
        uart_baud=115200,
    ),
    # Cap-Bus SPI on the Zero board rides the Pi's spi0 controller (shared
    # with the ST7789V LCD on spi0.0) — NOT the GPIO40/G14/G39 Cap-Bus SPI
    # pins used on Cardputer-Adv. Values below are confirmed on real
    # CardputerZero hardware (SP3 Passo 1 spike, 2026-09-25): CC1101
    # VERSION=0x14 and ST25R3916 identity=0x2A were read live using these
    # exact descriptors. See docs/superpowers/specs/2026-09-25-cap-hal-rebase-design.md
    # and the project-cap-cc1101-nfc memory for the full bring-up sequence.
    rf_pins=RfPins(
        spi_bus=0,
        spi_dev=1,          # /dev/spidev0.1 — plug-and-play as `pi`, no overlay
        cs_pin=-1,          # kernel-managed CS (vendor driver: cs_gpio=-1)
        sw0_pin=14,         # gpiochip0 line 14 — CC1101_RF_SW0 (band select)
        g0_pin=15,          # gpiochip0 line 15 — CC1101_GDO0 (rising-edge input)
        spi_mode=0,
        spi_speed_hz=500_000,
        power_strategy="cc1101_nfc",   # GPIO26 POWER_EN + EXT5V
        overlay=None,
        ext5v=True,
    ),
    nfc_pins=NfcPins(
        spi_bus=0,
        spi_dev=2,          # /dev/spidev0.2 — needs the overlay below
        cs_pin=-1,          # kernel-managed CS2 (GPIO22, via the overlay)
        irq_pin=23,         # gpiochip0 line 23 — ST25R3916 IRQ (rising-edge)
        spi_mode=1,
        spi_speed_hz=5_000_000,
        power_strategy="cc1101_nfc",   # shared GPIO26 POWER_EN + EXT5V with CC1101
        overlay=CapOverlay(
            name="spi0-spidev2-gpio22-overlay",
            dtbo_path="/boot/firmware/overlays/spi0-spidev2-gpio22-overlay.dtbo",
            helper="flint-cap-overlay",
        ),
        ext5v=True,
    ),
    lora_pins=LoraPins(
        spi_bus=0,
        spi_dev=1,          # /dev/spidev0.1 (same node as CC1101; only one cap is plugged at a time)
        nss_pin=-1,         # kernel-managed CS (vendor: RadioLib Module(cs=NC, ...))
        rst_pin=26,         # gpiochip0 line 26 — SX1262 RST
        irq_pin=23,         # gpiochip0 line 23 — SX1262 DIO1 / IRQ
        busy_pin=22,        # gpiochip0 line 22 — SX1262 BUSY
        i2c_bus=1,          # PI4IOE5V6408 antenna switch on /dev/i2c-1
        spi_mode=0,
        # spi_speed_hz left at the RfPins-style default (1 MHz) — not yet
        # confirmed on device; LoRa is unvalidated (SP3 §5, milestone 3).
        power_strategy="lora",
        ext5v=True,
        i2c_addr=0x43,
    ),
)
