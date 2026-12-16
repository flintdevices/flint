from flint.core.tool import flint_tool
from flint.core.i18n import N_
from flint.hal.boards.profile import IrPins
from flint.ui.hw_settings_base import HwSettingsBase


@flint_tool
class IrSettings(HwSettingsBase):
    id = "ir_settings"
    name = N_("Settings")
    category = N_("IR")
    icon = None
    help_text = N_("""\
Choose Onboard, Custom or None for the IR transceiver.

# Note
The actual TX/RX GPIO is set by a device-tree
overlay at boot, not read from this form. Custom's
GPIO fields are a record of your overlay config,
not something flint applies at runtime.

# Controls
▲▼      Navigate rows
◄ ►     Change value
OK      Save
ESC     Exit
""")
    hw_category = "ir"
    pins_class = IrPins
    board_pins_attr = "ir_pins"
