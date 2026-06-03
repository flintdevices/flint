from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BluetoothctlTool(ShellTool):
    id = "bluetoothctl"
    name = "Bluetoothctl"
    category = "Bluetooth"
    icon = ""  # fa-bluetooth
    tool_yaml = "tools/ble/shell_tools/bluetoothctl.yaml"
