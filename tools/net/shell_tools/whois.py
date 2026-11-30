from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class WhoisTool(ShellTool):
    id = "whois"
    name = "Whois"
    category = "Network"
    icon = chr(0xF0AC)  # fa-globe
    help_text = """\
Query domain and IP registration information.

# Controls
OK      Run
ESC     Exit
"""
    tool_yaml = "tools/net/shell_tools/whois.yaml"
