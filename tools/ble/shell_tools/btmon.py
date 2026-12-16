from flint.core.i18n import N_
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BtmonTool(ShellTool):
    id = "btmon"
    name = N_("Btmon")
    category = N_("Bluetooth")
    icon = ""  # fa-bluetooth
    help_text = N_("""\
Bluetooth monitor — captures and displays HCI packets.

# Controls
OK      Start / stop capture
ESC     Exit
""")
    tool_yaml = "tools/ble/shell_tools/btmon.yaml"
