from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class KismetTool(ShellTool):
    id = "kismet"
    name = "Kismet"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
Wireless network detector, sniffer, and IDS.

# Controls
OK      Run
ESC     Exit
"""
    tool_yaml = "tools/wifi/shell_tools/kismet.yaml"
