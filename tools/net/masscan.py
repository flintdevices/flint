from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class MasscanTool(ShellTool):
    id = "masscan"
    name = "Masscan"
    category = "Network"
    tool_yaml = "tools/net/masscan.yaml"
