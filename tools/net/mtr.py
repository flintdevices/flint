from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class MtrTool(ShellTool):
    id = "mtr"
    name = "MTR"
    category = "Network"
    icon = ""  # fa-route
    tool_yaml = "tools/net/mtr.yaml"
