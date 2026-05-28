from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class UbertoothTool(ShellTool):
    id = "ubertooth"
    name = "Ubertooth"
    category = "Bluetooth"
    tool_yaml = "tools/ble/ubertooth.yaml"
