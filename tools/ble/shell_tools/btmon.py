from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BtmonTool(ShellTool):
    id = "btmon"
    name = "Btmon"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    help_text = """\
Bluetooth monitor — captures and displays HCI packets.

# Controls
OK      Start / stop capture
ESC     Exit
"""
    tool_yaml = "tools/ble/shell_tools/btmon.yaml"
