import os
from importlib.metadata import version, PackageNotFoundError

try:
    VERSION = version("flint")
except PackageNotFoundError:
    VERSION = "0.0.0"

TARGET_CARDPUTER  = "cardputer"
TARGET_EMULATOR   = "emulator"
TARGET_FLIPPERONE = "flipperone"
TARGET_RPI3B      = "rpi3b"
TARGET_RPI3B_EINK = "rpi3b-eink"

FLINT_TARGET  = os.environ.get("FLINT_TARGET", TARGET_EMULATOR)
USE_MOCK_HAL  = os.environ.get("FLINT_MOCK_HAL", "0") == "1"
HEADLESS      = os.environ.get("FLINT_HEADLESS", "0") == "1"
WEB_AUTO      = os.environ.get("FLINT_WEB", "0") == "1"
WEB_PORT      = int(os.environ.get("FLINT_WEB_PORT", "8080"))

DISPLAY_WIDTH  = 320
DISPLAY_HEIGHT = 170

EMULATOR_SCALE  = 2
EMULATOR_WIDTH  = DISPLAY_WIDTH  * EMULATOR_SCALE
EMULATOR_HEIGHT = DISPLAY_HEIGHT * EMULATOR_SCALE

TARGET_FPS = 30
