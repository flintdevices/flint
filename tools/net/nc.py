from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NetcatTool(ShellTool):
    id = "nc"
    name = "Netcat"
    category = "Network"
    icon = ""  # fa-terminal
    tool_yaml = "tools/net/nc.yaml"
