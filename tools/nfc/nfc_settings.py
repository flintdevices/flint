from flint.core.tool import flint_tool
from flint.hal.boards.profile import NfcPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class NfcSettings(HwSettingsBase):
    id = "nfc_settings"
    name = "Settings"
    category = "NFC"
    icon = None
    help_text = """\
Configure NFC module pins and protocol options.

# Controls
▲▼      Navigate
◄ ►     Change value
OK      Save
ESC     Exit
"""
    hw_category = "nfc"
    pins_class = NfcPins
    board_pins_attr = "nfc_pins"
    onboard_label = "Cap CC1101"
