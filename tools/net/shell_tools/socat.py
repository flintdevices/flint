from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class SocatTool(ShellTool):
    id = "socat"
    name = "Socat"
    category = "Network"
    icon = chr(0xF120)  # fa-terminal
    help_text = """\
# Socat
Bidirectional data relay between two streams.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/socat.yaml"
