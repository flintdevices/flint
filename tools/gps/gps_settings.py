from flint.core.tool import flint_tool
from flint.hal.boards.profile import GpsPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class GpsSettings(HwSettingsBase):
    id = "gps_settings"
    name = "Settings"
    category = "GPS"
    icon = None
    help_text = """\
# GPS Settings
Configure GPS module pins and baud rate.

# Controls
▲▼      Navigate
◄ ►     Change value
OK      Save
BACK    Exit
"""
    hw_category = "gps"
    pins_class = GpsPins
    board_pins_attr = "gps_pins"
