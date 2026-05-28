from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NmapTool(ShellTool):
    id = "nmap"
    icon = ""  # fa-crosshairs
    tool_yaml = "tools/net/nmap.yaml"
