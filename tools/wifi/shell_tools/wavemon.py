from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WavemonTool(ShellTool):
    id = "wavemon"
    name = "Wavemon"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
# Wavemon
Wi-Fi signal strength and quality monitor.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/wifi/shell_tools/wavemon.yaml"
