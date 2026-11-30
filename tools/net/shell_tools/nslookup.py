from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool


@flint_tool
class NslookupTool(ShellTool):
    id = "nslookup"
    name = "Nslookup"
    category = "Network"
    icon = chr(0xF0AC)  # fa-globe
    help_text = """\
DNS name server lookup.

# Controls
OK      Run
ESC     Exit
"""
    tool_yaml = "tools/net/shell_tools/nslookup.yaml"
