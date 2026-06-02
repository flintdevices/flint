"""BoardProfile for Raspberry Pi 3B.

Pinmap is a PLACEHOLDER — actual GPIO/SPI assignments for CC1101, ST25R3916,
and SX1262 on RPi3B have not been measured or confirmed. Do NOT invent values.

Using real hardware HALs on this board will raise NotImplementedError until
the pinmap is populated from the actual hardware schematics.
"""
from flint.hal.boards.profile import BoardProfile
from flint.hal.capabilities import DeviceCapabilities
from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT

RPI3B_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,   # RPi3B can use a USB keyboard
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    ),
    rf_pins=None,    # PENDING: RPi3B CC1101 pinmap TBD
    nfc_pins=None,   # PENDING: RPi3B ST25R3916 pinmap TBD
    lora_pins=None,  # PENDING: RPi3B SX1262 + GPS UART pinmap TBD
)
