from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NmcliTool(ShellTool):
    id = "nmcli"
    name = "Nmcli"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    tool_yaml = "tools/wifi/shell_tools/nmcli.yaml"
