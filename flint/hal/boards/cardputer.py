"""BoardProfile for M5Stack CardputerZero / Cardputer-Adv."""
from flint.hal.boards.profile import BoardProfile, GpsPins, IrPins, RfPins, NfcPins, LoraPins
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    ir_pins=IrPins(tx_gpio=12, rx_gpio=13),
    gps_pins=GpsPins(
        uart_port="/dev/ttyS1",
        uart_baud=115200,
    ),
    # Cap-Bus → EXT 2.54-14P → CM0 GPIO mapping.
    # Cap modules share SPI0 on the EXT connector (one HAT at a time).
    # SPI0 bus: CLK=G11(EXT 7L), MOSI=G10(EXT 9L), MISO=G9(EXT 11L).
    rf_pins=RfPins(
        spi_bus=0,
        spi_dev=0,
        cs_pin=14,   # G14 (EXT 14R) — CC1101_CS
        sw0_pin=23,  # G23 (EXT 3L)  — CC1101_RF_SW0 (0/1/11 = 315/433/868 MHz)
        g0_pin=26,   # G26 (EXT 1L)  — CC1101_GDO0
    ),
    nfc_pins=NfcPins(
        spi_bus=0,
        spi_dev=1,
        cs_pin=3,    # G3 (EXT 10R)  — NFC_CS (ST25R3916)
        irq_pin=2,   # G2 (EXT 8R)   — NFC_IRQ
        # POWER_EN on Cap-CC1101 is at EXT 7L = G11 (SPI0_CLK).
        # Must be driven high before SPI transactions; tie high via GPIO before SPI init.
    ),
    lora_pins=LoraPins(
        spi_bus=0,
        spi_dev=0,
        nss_pin=14,  # G14 (EXT 14R) — LoRa_NSS
        rst_pin=11,  # G11 (EXT 7L)  — LoRa_RST (same pin as SPI0_CLK; safe only when SPI idle)
        irq_pin=2,   # G2  (EXT 8R)  — LoRa_IRQ / DIO1
        busy_pin=3,  # G3  (EXT 10R) — LoRa_BUSY
        # PI4IOE antenna switch on Cap-LoRa: SCL=G22 (EXT 5L).
        # SDA has no GPIO on CardputerZero EXT (EXT PIN 4L = GND).
        # PI4IOE cannot be driven via HAL — antenna switch is non-functional on CardputerZero.
        i2c_bus=None,
    ),
)
