from flint.core.tool import flint_tool
from flint.hal.boards.profile import RfPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class RfSettings(HwSettingsBase):
    id = "rf_settings"
    name = "Settings"
    category = "RF"
    icon = None
    hw_category = "rf"
    pins_class = RfPins
    board_pins_attr = "rf_pins"
