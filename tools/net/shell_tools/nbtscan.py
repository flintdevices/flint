from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NbtscanTool(ShellTool):
    id = "nbtscan"
    name = "NBT Scan"
    category = "Network"
    icon = chr(0xF05B)  # fa-crosshairs
    help_text = """\
# NBTScan
NetBIOS name table scanner.

# Controls
OK      Run scan
BACK    Exit
"""
    tool_yaml = "tools/net/shell_tools/nbtscan.yaml"
