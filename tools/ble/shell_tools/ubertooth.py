from flint.core.i18n import N_
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class UbertoothTool(ShellTool):
    id = "ubertooth"
    name = N_("Ubertooth")
    category = N_("Bluetooth")
    icon = ""  # fa-bluetooth
    help_text = N_("""\
Ubertooth One Bluetooth sniffer.

# Controls
OK      Start capture
ESC     Exit
""")
    tool_yaml = "tools/ble/shell_tools/ubertooth.yaml"
