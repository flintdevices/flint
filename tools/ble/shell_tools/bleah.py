from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BleahTool(ShellTool):
    id = "bleah"
    name = "Bleah"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    help_text = """\
BLE scanner and enumerator wrapping the bleah tool.

# Controls
OK      Run / stop scan
ESC     Exit
"""
    tool_yaml = "tools/ble/shell_tools/bleah.yaml"
