from flint.core.tool import flint_tool
from flint.hal.boards.profile import IrPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class IrSettings(HwSettingsBase):
    id = "ir_settings"
    name = "Settings"
    category = "IR"
    icon = None
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"
