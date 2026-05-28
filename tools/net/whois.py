from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WhoisTool(ShellTool):
    id = "whois"
    name = "Whois"
    category = "Network"
    icon = ""  # fa-globe
    tool_yaml = "tools/net/whois.yaml"
