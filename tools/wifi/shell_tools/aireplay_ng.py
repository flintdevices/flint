from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AireplayNgTool(ShellTool):
    id = "aireplay_ng"
    name = "Aireplay-ng"
    category = "WiFi"
    icon = chr(0xF0E7)  # fa-bolt
    tool_yaml = "tools/wifi/shell_tools/aireplay_ng.yaml"
