from flint.core.i18n import N_
from flint.core.tool import flint_tool
from flint.hal.boards.profile import RfPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class RfSettings(HwSettingsBase):
    id = "rf_settings"
    name = N_("Settings")
    category = N_("RF")
    icon = None
    help_text = N_("""\
Configure CC1101 RF module pins and frequency.

# Controls
▲▼      Navigate
◄ ►     Change value
OK      Save
ESC     Exit
""")
    hw_category = "rf"
    pins_class = RfPins
    board_pins_attr = "rf_pins"
    onboard_label = "Cap CC1101"
