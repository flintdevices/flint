from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AirmonNgTool(ShellTool):
    id = "airmon_ng"
    name = "Airmon-ng"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    tool_yaml = "tools/wifi/shell_tools/airmon_ng.yaml"
