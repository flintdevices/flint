from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class FpingTool(ShellTool):
    id = "fping"
    name = "Fping"
    category = "Network"
    icon = chr(0xF4D7)  # fa-route
    tool_yaml = "tools/net/shell_tools/fping.yaml"
