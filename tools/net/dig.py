from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class DigTool(ShellTool):
    id = "dig"
    name = "Dig"
    category = "Network"
    icon = ""  # fa-globe
    tool_yaml = "tools/net/dig.yaml"
