from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class MasscanTool(ShellTool):
    id = "masscan"
    name = "Masscan"
    category = "Network"
    icon = chr(0xF05B)  # fa-crosshairs
    help_text = """\
# Masscan
Extremely fast TCP port scanner.

# Controls
OK      Run scan
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/masscan.yaml"
