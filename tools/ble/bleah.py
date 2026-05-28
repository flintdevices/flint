from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BleahTool(ShellTool):
    id = "bleah"
    name = "Bleah"
    category = "Bluetooth"
    tool_yaml = "tools/ble/bleah.yaml"
