from flint.core.tool import flint_tool
from flint.hal.boards.profile import NfcPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class NfcSettings(HwSettingsBase):
    id = "nfc_settings"
    name = "Settings"
    category = "NFC"
    icon = None
    hw_category = "nfc"
    pins_class = NfcPins
    board_pins_attr = "nfc_pins"
