from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class KismetTool(ShellTool):
    id = "kismet"
    name = "Kismet"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Kismet
Wireless network detector, sniffer, and IDS.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/kismet.yaml"
