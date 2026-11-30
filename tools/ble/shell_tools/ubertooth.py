from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class UbertoothTool(ShellTool):
    id = "ubertooth"
    name = "Ubertooth"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    help_text = """\
Ubertooth One Bluetooth sniffer.

# Controls
OK      Start capture
ESC     Exit
"""
    tool_yaml = "tools/ble/shell_tools/ubertooth.yaml"
