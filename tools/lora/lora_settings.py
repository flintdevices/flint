from flint.core.tool import flint_tool
from flint.hal.boards.profile import LoraPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class LoraSettings(HwSettingsBase):
    id = "lora_settings"
    name = "Settings"
    category = "LoRa"
    icon = None
    help_text = """\
Configure LoRa module frequency, spreading factor, and bandwidth.

# Controls
▲▼      Navigate rows
◄ ►     Change value
OK      Save
ESC     Exit
"""
    hw_category = "lora"
    pins_class = LoraPins
    board_pins_attr = "lora_pins"
    onboard_label = "Cap LoRa-1262"
