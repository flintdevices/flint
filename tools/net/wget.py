from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WgetTool(ShellTool):
    id = "wget"
    name = "Wget"
    category = "Network"
    icon = ""  # fa-globe
    tool_yaml = "tools/net/wget.yaml"
