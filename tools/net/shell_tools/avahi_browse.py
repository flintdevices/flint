from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class AvahiBrowseTool(ShellTool):
    id = "avahi_browse"
    name = "Avahi Browse"
    category = "Network"
    icon = chr(0xF1C0)  # fa-database
    help_text = """\
Discovers mDNS/DNS-SD services on the local network.

# Controls
OK      Run
ESC     Exit
"""
    tool_yaml = "tools/net/shell_tools/avahi_browse.yaml"
