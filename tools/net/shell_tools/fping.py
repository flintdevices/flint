from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class FpingTool(ShellTool):
    id = "fping"
    name = "Fping"
    category = "Network"
    icon = chr(0xF4D7)  # fa-route
    help_text = """\
# Fping
Fast ping tool — sends ICMP to multiple targets.

# Controls
OK      Run
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/fping.yaml"
