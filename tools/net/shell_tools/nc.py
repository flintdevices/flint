from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NetcatTool(ShellTool):
    id = "nc"
    name = "Netcat"
    category = "Network"
    icon = chr(0xF120)  # fa-terminal
    help_text = """\
# Netcat
TCP/UDP networking utility — connect or listen.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/nc.yaml"
