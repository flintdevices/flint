"""BoardProfile for M5Stack CardputerZero / Cardputer-Adv."""
from flint.hal.boards.profile import BoardProfile, IrPins, GpsPins, RfPins, NfcPins, LoraPins
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

CARDPUTER_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    ir_pins=None,      # onboard IR GPIO not yet confirmed from schematics
    gps_pins=GpsPins(
        uart_port="/dev/ttyS1",
        uart_baud=115200,
    ),
    rf_pins=RfPins(
        spi_bus=1,
        spi_dev=0,
        cs_pin=5,    # G5
        sw0_pin=13,  # G13 — band select
        g0_pin=15,   # G15 — GDO0
    ),
    nfc_pins=NfcPins(
        spi_bus=1,
        spi_dev=1,
        cs_pin=6,    # G6
        irq_pin=4,   # G4
    ),
    lora_pins=LoraPins(
        spi_bus=1,
        spi_dev=0,
        nss_pin=5,    # G5
        rst_pin=3,    # G3
        irq_pin=4,    # G4 — DIO1
        busy_pin=6,   # G6
        i2c_bus=1,    # G8/G9 — PI4IOE antenna switch
    ),
)
