"""BoardProfile for RPi 3B+ + Waveshare 2.13" V4 e-ink HAT (SSD1680).

GPIO wiring (HAT standard):
  RST=17, DC=25, CS=8 (SPI0_CE0), BUSY=24, MOSI=10, CLK=11
"""
from flint.hal.boards.profile import BoardProfile
from flint.hal.capabilities import DeviceCapabilities, PixelFormat

RPI3B_EINK_PROFILE = BoardProfile(
    capabilities=DeviceCapabilities(
        has_keyboard=True,
        display_width=250,
        display_height=122,
        pixel_format=PixelFormat.MONO1BIT,
        display_refresh_interval_ms=2000,
        soft_key_count=5,
        # Same RPi 3B SoC/combo chip as flint/hal/boards/rpi3b.py; only the
        # display differs.
        has_ble=True,
    ),
    ir_pins=None,
    gps_pins=None,
    rf_pins=None,
    nfc_pins=None,
    lora_pins=None,
)
