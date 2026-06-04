"""BoardProfile for Raspberry Pi 3B.

Pinmap is a PLACEHOLDER — GPIO/SPI assignments for all modules have not
been measured or confirmed. Do NOT invent values.
"""
from flint.hal.boards.profile import BoardProfile
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

RPI3B_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    ir_pins=None,    # PENDING: no onboard IR on RPi3B
    gps_pins=None,   # PENDING: RPi3B GPS UART pinmap TBD
    rf_pins=None,    # PENDING: RPi3B CC1101 pinmap TBD
    nfc_pins=None,   # PENDING: RPi3B ST25R3916 pinmap TBD
    lora_pins=None,  # PENDING: RPi3B SX1262 pinmap TBD
)
