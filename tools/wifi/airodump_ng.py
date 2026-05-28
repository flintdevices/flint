from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AirodumpNgTool(ShellTool):
    id = "airodump_ng"
    name = "Airodump-ng"
    category = "WiFi"
    icon = ""  # fa-wifi
    tool_yaml = "tools/wifi/airodump_ng.yaml"
