"""BoardProfile for M5Stack CardputerZero / Cardputer-Adv."""
from flint.hal.boards.profile import BoardProfile, GpsPins, IrPins, RfPins, NfcPins, LoraPins
from flint.hal.capabilities import DeviceCapabilities, PixelFormat

CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=320,
        display_height=170,
        pixel_format=PixelFormat.RGB565,
        display_refresh_interval_ms=0,
    ),
    ir_pins=IrPins(tx_gpio=12, rx_gpio=13),  # dtoverlay=pwm-ir-tx,gpio_pin=12 / dtoverlay=gpio-ir,gpio_pin=13
    gps_pins=GpsPins(
        # ATGM336H UART: GPS TX→GPIO15 (host UART RX), GPS RX←GPIO13 (host UART TX)
        # Confirmed from Cap-LoRa-1262 module silkscreen.
        uart_port="/dev/ttyS1",
        uart_baud=115200,
    ),
    # Cap-Bus SPI: SCK=GPIO40, MOSI=GPIO14, MISO=GPIO39
    # (confirmed from Cap-LoRa-1262 and Cap-CC1101 module silkscreens)
    # The Linux spi_bus/spi_dev values require the Cap module DTS overlay to confirm.
    # All control GPIOs (NSS/CS, RST, IRQ, BUSY/SW) are confirmed from silkscreen.
    rf_pins=RfPins(
        spi_bus=0,   # TBD — Cap-Bus SPI is GPIO40/G14/G39, not SPI0; overlay pending
        spi_dev=0,
        cs_pin=5,    # G5  — CC1101_CS (NSS)
        sw0_pin=3,   # G3  — CC1101_RF_SW0 (band select, 0/1 = 315/433 MHz)
        g0_pin=4,    # G4  — CC1101_GDO0 (interrupt / carrier sense)
    ),
    nfc_pins=NfcPins(
        spi_bus=0,   # TBD — shares Cap-Bus SPI; overlay pending
        spi_dev=1,
        cs_pin=8,    # G8  — ST25R3916 CS
        irq_pin=9,   # G9  — ST25R3916 IRQ
    ),
    lora_pins=LoraPins(
        spi_bus=0,   # TBD — Cap-Bus SPI is GPIO40/G14/G39; overlay pending
        spi_dev=0,
        nss_pin=5,   # G5  — SX1262 NSS
        rst_pin=3,   # G3  — SX1262 RST
        irq_pin=4,   # G4  — SX1262 DIO1 / IRQ
        busy_pin=6,  # G6  — SX1262 BUSY
        # PI4IOE antenna switch: I2C addr=0x43, SDA=GPIO8, SCL=GPIO9
        # I2C bus number TBD from Cap overlay DTS.
        i2c_bus=None,
    ),
)
