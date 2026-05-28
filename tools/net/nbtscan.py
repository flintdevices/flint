from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NbtscanTool(ShellTool):
    id = "nbtscan"
    name = "NBT Scan"
    category = "Network"
    icon = ""  # fa-crosshairs
    tool_yaml = "tools/net/nbtscan.yaml"
