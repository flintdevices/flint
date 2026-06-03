from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BtmonTool(ShellTool):
    id = "btmon"
    name = "Btmon"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    tool_yaml = "tools/ble/shell_tools/btmon.yaml"
