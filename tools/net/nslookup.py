from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NslookupTool(ShellTool):
    id = "nslookup"
    name = "Nslookup"
    category = "Network"
    icon = ""  # fa-globe
    tool_yaml = "tools/net/nslookup.yaml"
