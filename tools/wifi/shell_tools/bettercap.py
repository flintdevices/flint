from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class BettercapTool(ShellTool):
    id = "bettercap"
    name = "Bettercap"
    category = "WiFi"
    icon = chr(0xF0E7)  # fa-bolt
    help_text = """\
Swiss-army knife for network attacks and monitoring.

# Controls
OK      Run
ESC     Exit
"""
    tool_yaml = "tools/wifi/shell_tools/bettercap.yaml"
